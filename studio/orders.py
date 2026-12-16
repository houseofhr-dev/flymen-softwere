"""Order setup, stage catalogue, and progress. Pricing workflows remain separate."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from .models import Order, StageDefinition, OrderStage, OrderFile, RecordChange


BUILTINS = [('cutting', 'Cutting'), ('costing', 'Costing'), ('billing', 'Billing')]


def seed_stages(order, actor):
    for position, (code, name) in enumerate(BUILTINS, 1):
        OrderStage.objects.get_or_create(order=order, code=code, defaults={'name': name,
            'position': position, 'created_by': actor.username if actor else '',
            'updated_by': actor.username if actor else '', 'updated_at': timezone.now()})


def details(order, staff=False):
    from .production import OWNER_STAGES, details as production_details, order_status_label
    stages = list(order.stages.all())
    if staff:
        stages = [s for s in stages if s.code not in OWNER_STAGES]
    files = list(order.files.all())
    active = next((s for s in stages if s.state == 'active'), None)
    stage_name = active.name if active and order.status not in ('delivered', 'cancelled', 'ready', 'draft') else order_status_label(order, staff)
    production = production_details(order, staff)['production']
    closed = production['quantities_locked']
    if closed:
        stage_name = 'Complete' if staff else production['bill']['status']
    return {'production': production, 'production_closed': closed, 'stage_name': stage_name,
        'stages': [{'id': item.pk, 'definition': item.definition_id, 'name': item.name,
                    'code': item.code, 'position': position if staff else item.position, 'state': item.state,
                    'notes': item.notes, 'updated_by': item.updated_by, 'updated_at': item.updated_at}
                   for position, item in enumerate(stages, 1)],
        'files': [{'id': item.pk, 'name': item.name, 'kind': item.kind, 'size': item.size,
                   'uploaded_by': item.uploaded_by, 'uploaded_at': item.uploaded_at,
                   'url': f'/order-files/{item.pk}/',
                   'preview': f'/order-files/{item.pk}/?preview=1' if item.image_type else ''} for item in files]}



def change_log(order, actor, action, message):
    Order.objects.filter(pk=order.pk).update(updated_by=actor.username, updated_at=timezone.now())
    RecordChange.objects.create(kind='order', record_id=order.pk, actor=actor.username, action=action, description=message[:300])


def mutate(action, data, actor):
    from .services import record
    if action.startswith('stage.'):
        raise ValidationError('Stages belong to an order. Open that order to manage its stages.')
    if action == 'order_file.delete':
        item = record(OrderFile, data.get('id'))
        item.order.require_active()
        from .production import editable_pricing
        editable_pricing(item.order)
        order, storage, path = item.order, item.file.storage, item.file.name
        message = f'File removed · {order.number} · {item.name}'
        item.delete()
        transaction.on_commit(lambda: storage.delete(path))
        change_log(order, actor, 'file.delete', message)
        return message
    from .production import checked_order, reorder, text, stamp
    if action == 'order_stage.add':
        order = checked_order(record(Order, data.get('order')), actor, owner_only=True)
        if order.stages.count() >= 100:
            raise ValidationError('Use up to 100 stages per order.')
        code = data.get('code', '')
        if code not in dict(BUILTINS) and code != '':
            raise ValidationError('Choose a valid stage function.')
        if code and order.stages.filter(code=code).exists():
            raise ValidationError('This built-in stage is already in this order.')
        name = text(data.get('name') or dict(BUILTINS).get(code), 'Stage name', 80, True)
        if order.stages.filter(name__iexact=name).exists():
            raise ValidationError('Use a different stage name within this order.')
        item = OrderStage(order=order, name=name, code=code)
        stamp(item, actor)
        reorder(order, item, data.get('position', order.stages.count()))
        if order.status == 'ready':
            order.status = 'confirmed'
            order.save(update_fields=['status'])
        message = f'Stage added · {order.number} · {name}'
    elif action in ('order_stage.save', 'order_stage.delete', 'order_stage.configure'):
        item = record(OrderStage, data.get('id'))
        order = checked_order(item.order, actor, owner_only=True)
        if action == 'order_stage.delete':
            if item.state != 'pending' or item.notes or item.expenses.exists() or item.quantity_changes.exists():
                raise ValidationError('Only unused, pending stages without notes or history can be removed.')
            if order.stages.count() == 1:
                raise ValidationError('Keep at least one stage in the order.')
            if item.code == 'cutting' and order.cutting_books.exists() or item.code in ('costing', 'billing') and order.bills.exists():
                raise ValidationError('This built-in stage has production history and cannot be removed.')
            if item.code == 'costing' and (order.costing_extras or order.costing_commissions or any(b.extras or b.commissions for b in order.cutting_books.all())):
                raise ValidationError('This costing stage has saved prices and cannot be removed.')
            if (item.code in ('costing', 'billing') and order.selling_price_override is not None
                    and not order.stages.exclude(pk=item.pk).filter(code__in=['costing', 'billing']).exists()):
                raise ValidationError('Restore the calculated price before removing the last pricing stage.')
            message = f'Stage removed · {order.number} · {item.name}'
            item.delete()
            for position, remaining in enumerate(order.stages.all(), 1):
                remaining.position = position
                remaining.save(update_fields=['position'])
            if not order.stages.exclude(state='done').exists():
                order.status = 'ready'
                order.save(update_fields=['status'])
        elif action == 'order_stage.configure':
            name = text(data.get('name'), 'Stage name', 80, True)
            if order.stages.filter(name__iexact=name).exclude(pk=item.pk).exists():
                raise ValidationError('Use a different stage name within this order.')
            item.name = name
            stamp(item, actor)
            reorder(order, item, data.get('position', item.position))
            message = f'Stage updated · {order.number} · {item.name}'
        else:
            from .production import set_stage
            item.notes = text(data.get('notes', item.notes), 'Notes', 3000)
            set_stage(order, item, data.get('state', item.state), actor)
            message = f'Stage updated · {order.number} · {item.name} · {item.get_state_display()}'
    else:
        raise ValidationError('Unknown order action.')
    change_log(order, actor, action.split('.')[1], message)
    return message
