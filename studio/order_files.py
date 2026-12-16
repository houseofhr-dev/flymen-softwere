"""Private order uploads: only owners write; assigned staff may read their orders."""
import hashlib
from pathlib import Path
from uuid import UUID
from PIL import Image, UnidentifiedImageError
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import transaction, IntegrityError
from django.db.models import F
from django.http import FileResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from .access import employee_for, owners_only
from .models import Order, OrderFile, Workspace, Activity
from .views import api_auth
from .orders import change_log

LIMIT = 25 * 1024 * 1024


def accessible(order, user):
    staff = employee_for(user)
    if staff and (order.archived or staff.archived or not staff.login_enabled or not user.is_active or
                  order.status in ('draft', 'cancelled') or not order.assigned_staff.filter(pk=staff.pk).exists()):
        raise PermissionDenied('This order is not assigned to you.')


def file_image_type(upload):
    try:
        upload.seek(0)
        with Image.open(upload) as picture:
            if picture.width * picture.height > 25000000:
                return ''
            format_name = picture.format
            picture.verify()
        return {'JPEG': 'image/jpeg', 'PNG': 'image/png', 'WEBP': 'image/webp'}.get(format_name, '')
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        return ''
    finally:
        upload.seek(0)


@require_POST
@api_auth
@owners_only
def upload(request, order_id):
    stored = None
    try:
        file = request.FILES.get('file')
        if not file or not 0 < file.size <= LIMIT:
            raise ValidationError('Choose a file between 1 byte and 25 MB.')
        kind = request.POST.get('kind', 'media')
        if kind not in ('cover', 'mockup', 'media'):
            raise ValidationError('Choose Cover, Mockup or Media.')
        key = UUID(request.POST['request_id'])
        revision = int(request.POST['revision'])
        name = Path(file.name.replace('\\', '/')).name[:200].strip() or 'attachment'
        image_type = file_image_type(file)
        if kind == 'cover' and not image_type:
            raise ValidationError('Use a valid JPG, PNG or WebP cover image, up to 25 megapixels.')
        digest = hashlib.sha256(f'{request.user.pk}:{order_id}:{kind}:{name}:'.encode())
        for chunk in file.chunks():
            digest.update(chunk)
        file.seek(0)
        checksum = digest.hexdigest()
        with transaction.atomic():
            order = Order.objects.get(pk=order_id)
            order.require_active()
            from .production import editable_pricing
            editable_pricing(order)
            prior = OrderFile.objects.filter(request_key=key).first()
            if prior:
                if prior.digest != checksum:
                    raise ValidationError('This upload request was already used for another file.')
                return JsonResponse({'message': 'Already uploaded', 'id': prior.pk})
            if not Workspace.objects.filter(pk=1, revision=revision).update(revision=F('revision') + 1, updated_at=timezone.now()):
                return JsonResponse({'error': 'The workspace changed. Refresh and upload again.', 'conflict': True}, status=409)
            if order.files.count() >= 100:
                raise ValidationError('This order already has 100 files. Remove a file before adding another.')
            if kind == 'cover':
                order.files.filter(kind='cover').update(kind='media')
            item = OrderFile(order=order, name=name, kind=kind, size=file.size, image_type=image_type,
                             uploaded_by=request.user.username, request_key=key, digest=checksum)
            item.file.save(name, file, save=False)
            stored = (item.file.storage, item.file.name)
            item.save()
            message = f'File uploaded · {order.number} · {name}'
            change_log(order, request.user, 'file.upload', message)
            Activity.objects.create(actor=request.user.username, description=message[:300])
        stored = None
        return JsonResponse({'message': 'File uploaded', 'id': item.pk})
    except Order.DoesNotExist:
        return JsonResponse({'error': 'This order no longer exists.'}, status=404)
    except ValidationError as error:
        return JsonResponse({'error': ' '.join(error.messages)}, status=400)
    except (ValueError, TypeError, KeyError, IntegrityError):
        return JsonResponse({'error': 'Invalid upload. Refresh and try again.'}, status=400)
    finally:
        if stored:
            stored[0].delete(stored[1])


@require_GET
@api_auth
def download(request, file_id):
    try:
        item = OrderFile.objects.select_related('order').get(pk=file_id)
        accessible(item.order, request.user)
        preview = request.GET.get('preview') == '1'
        if preview and not item.image_type:
            return JsonResponse({'error': 'Preview is unavailable. Download this file instead.'}, status=400)
        response = FileResponse(item.file.open('rb'), as_attachment=not preview, filename=item.name,
                                content_type=item.image_type if preview else 'application/octet-stream')
        response['Cache-Control'] = 'private, no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        response['Content-Security-Policy'] = "default-src 'none'; sandbox"
        return response
    except PermissionDenied as error:
        return JsonResponse({'error': str(error)}, status=403)
    except (OrderFile.DoesNotExist, FileNotFoundError):
        return JsonResponse({'error': 'This file is unavailable.'}, status=404)
