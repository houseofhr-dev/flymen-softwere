"""Order setup, stage catalogue, and progress. Pricing workflows remain separate."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from .models import Order, StageDefinition, OrderStage, OrderFile, RecordChange


def seed_stages(order, actor):
    for definition in StageDefinition.objects.filter(archived=False):
        if definition.code:
            OrderStage.objects.get_or_create(order=order, definition=definition, defaults={
                'position': definition.position, 'created_by': actor.username if actor else '',
                'updated_by': actor.username if actor else '', 'updated_at': timezone.now()})


def details(order, staff=False):
    stages = list(order.stages.all())
    files = list(order.files.all())
    return {'stage_name': order.current_stage.name if order.current_stage and order.status not in ('delivered', 'cancelled', 'ready', 'draft') else order.get_status_display(),
        'stages': [{'id': item.pk, 'definition': item.definition_id, 'name': item.definition.name,
                    'code': item.definition.code or '', 'position': item.position, 'state': item.state,
                    'notes': '' if staff else item.notes, 'updated_by': item.updated_by, 'updated_at': item.updated_at}
                   for item in stages],
        'files': [{'id': item.pk, 'name': item.name, 'kind': item.kind, 'size': item.size,
                   'uploaded_by': item.uploaded_by, 'uploaded_at': item.uploaded_at,
                   'url': f'/order-files/{item.pk}/',
                   'preview': f'/order-files/{item.pk}/?preview=1' if item.image_type else ''} for item in files]}


def catalogue():
    return list(StageDefinition.objects.values('id', 'name', 'code', 'position', 'archived'))


def change_log(order, actor, action, message):
    Order.objects.filter(pk=order.pk).update(updated_by=actor.username, updated_at=timezone.now())
    RecordChange.objects.create(kind='order', record_id=order.pk, actor=actor.username, action=action, description=message[:300])


def mutate(action, data, actor):
    from .services import record
    if action.startswith('stage.'):
        item = record(StageDefinition, data['id']) if data.get('id') else StageDefinition()
        if action == 'stage.delete':
            if not item.pk:
                raise ValidationError('Choose a stage.')
            if item.code:
                raise ValidationError('Built-in stages keep their dedicated functions. You can rename them.')
            if item.order_stages.exists():
                item.archived = True
                item.save(update_fields=['archived'])
                return f'Stage hidden from new orders · {item.name}'
            name = item.name
            item.delete()
            return f'Stage deleted · {name}'
        if action == 'stage.restore':
            item.archived = False
            item.save(update_fields=['archived'])
            return f'Stage restored · {item.name}'
        if action != 'stage.save':
            raise ValidationError('Unknown stage action.')
        name = str(data.get('name', '')).strip()
        if not 1 <= len(name) <= 80:
            raise ValidationError('Enter a stage name of up to 80 characters.')
        if StageDefinition.objects.filter(name__iexact=name).exclude(pk=item.pk).exists():
            raise ValidationError('This stage already exists.')
        item.name = name
        try:
            item.position = int(data.get('position', item.position))
        except (ValueError, TypeError):
            raise ValidationError('Use a whole number for the stage position.')
        if not 0 <= item.position <= 999:
            raise ValidationError('Use a stage position between 0 and 999.')
        item.full_clean()
        item.save()
        return f'Stage saved · {name}'
    if action == 'order_file.delete':
        item = record(OrderFile, data.get('id'))
        order, storage, path = item.order, item.file.storage, item.file.name
        message = f'File removed · {order.number} · {item.name}'
        item.delete()
        transaction.on_commit(lambda: storage.delete(path))
        change_log(order, actor, 'file.delete', message)
        return message
    if action == 'order_stage.add':
        order = record(Order, data.get('order'))
        definition = record(StageDefinition, data.get('definition'))
        if definition.archived:
            raise ValidationError('Restore this stage before adding it.')
        if OrderStage.objects.filter(order=order, definition=definition).exists():
            raise ValidationError('This stage is already in the order.')
        item = OrderStage.objects.create(order=order, definition=definition, position=definition.position,
            created_by=actor.username, updated_by=actor.username, updated_at=timezone.now())
        message = f'Stage added · {order.number} · {definition.name}'
    elif action in ('order_stage.save', 'order_stage.delete'):
        item = record(OrderStage, data.get('id'))
        order = item.order
        if action == 'order_stage.delete':
            if item.definition.code:
                raise ValidationError('Built-in stages stay with the order.')
            if item.state != 'pending':
                raise ValidationError('Reset this stage to Pending before removing it.')
            if order.current_stage_id == item.definition_id:
                order.current_stage = None
                order.save(update_fields=['current_stage'])
            message = f'Stage removed · {order.number} · {item.definition.name}'
            item.delete()
        else:
            state = data.get('state', item.state)
            notes = str(data.get('notes', item.notes)).strip()
            if state not in ('pending', 'active', 'done') or len(notes) > 3000:
                raise ValidationError('Choose a valid stage status and use notes of up to 3,000 characters.')
            if order.status in ('cancelled', 'delivered'):
                raise ValidationError('Reopen the order before changing its stages.')
            if state == 'active':
                # Only one stage is marked in progress; completed stages retain their result.
                OrderStage.objects.filter(order=order, state='active').exclude(pk=item.pk).update(
                    state='pending', updated_by=actor.username, updated_at=timezone.now())
                order.current_stage = item.definition
                if item.definition.code in ('cutting', 'costing', 'billing'):
                    order.status = item.definition.code
                else:
                    order.status = 'confirmed'
                order.save(update_fields=['current_stage', 'status'])
            elif order.current_stage_id == item.definition_id and state == 'pending':
                order.current_stage = None
                order.status = 'confirmed'
                order.save(update_fields=['current_stage', 'status'])
            item.state, item.notes = state, notes
            item.updated_by, item.updated_at = actor.username, timezone.now()
            item.save(update_fields=['state', 'notes', 'updated_by', 'updated_at'])
            message = f'Stage updated · {order.number} · {item.definition.name} · {item.get_state_display()}'
    else:
        raise ValidationError('Unknown order action.')
    change_log(order, actor, action.split('.')[1], message)
    return message
