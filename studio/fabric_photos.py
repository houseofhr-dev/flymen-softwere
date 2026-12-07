"""Authenticated fabric samples; validated raster photos share the private media store."""
import hashlib
import io
import json
from uuid import UUID
from PIL import Image, ImageOps
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.db import transaction, IntegrityError
from django.db.models import F
from django.http import FileResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from .access import employee_for
from .models import FabricColor, FabricPhoto, MutationReceipt, Workspace, Activity, Order
from .views import api_auth
from .order_files import file_image_type
from .fabric_colors import mutate
from .production import checked_order


@require_POST
@api_auth
def upload(request):
    stored = []
    try:
        data = {k: request.POST.get(k, '') for k in ('id', 'order', 'name', 'hex')}
        files = request.FILES.getlist('photos')
        if len(files) > 8 or sum(f.size for f in files) > 24 * 1024 * 1024:
            raise ValidationError('Upload up to 8 photos and 24 MB in total.')
        key, revision = UUID(request.POST['request_id']), int(request.POST['revision'])
        digest = hashlib.sha256(json.dumps([request.user.pk, data], sort_keys=True).encode())
        processed = []
        for photo in files:
            if not 0 < photo.size <= 8 * 1024 * 1024 or not file_image_type(photo):
                raise ValidationError('Use JPG, PNG or WebP photos, up to 8 MB and 25 megapixels each.')
            digest.update(str(photo.size).encode() + b':')
            for chunk in photo.chunks():
                digest.update(chunk)
            photo.seek(0)
            with Image.open(photo) as source:
                picture = ImageOps.exif_transpose(source).convert('RGB')
                picture.thumbnail((1600, 1600))
                output = io.BytesIO()
                picture.save(output, 'JPEG', quality=88, optimize=True)
                processed.append(output.getvalue())
        checksum = digest.hexdigest()
        with transaction.atomic():
            if employee_for(request.user):
                if data['id']:
                    raise PermissionDenied('Only owners can edit shared fabrics.')
                try:
                    order = Order.objects.get(pk=data['order'])
                except Order.DoesNotExist:
                    raise ValidationError('Select an assigned order.')
                checked_order(order, request.user)
            prior = MutationReceipt.objects.filter(key=key).first()
            if prior:
                if prior.digest != checksum:
                    raise ValidationError('This upload request has already been used.')
                item = FabricColor.objects.get(pk=data['id']) if data['id'] else FabricColor.objects.get(upload_key=key)
                return JsonResponse({'message': 'Already saved', 'id': item.pk})
            if not Workspace.objects.filter(pk=1, revision=revision).update(revision=F('revision') + 1, updated_at=timezone.now()):
                return JsonResponse({'error': 'The workspace changed. Refresh and save again.', 'conflict': True}, status=409)
            mutate('fabric_color.save', data, request.user, incoming_photos=bool(processed))
            item = FabricColor.objects.get(pk=data['id']) if data['id'] else FabricColor.objects.get(name=data['name'].strip())
            if item.photos.count() + len(processed) > 8:
                raise ValidationError('Keep up to 8 photos per fabric.')
            if not data['id']:
                item.upload_key = key
                item.save(update_fields=['upload_key'])
            for content in processed:
                photo = FabricPhoto(fabric=item, size=len(content), uploaded_by=request.user.username)
                photo.file.save('fabric.jpg', ContentFile(content), save=False)
                stored.append((photo.file.storage, photo.file.name))
                photo.save()
            MutationReceipt.objects.create(key=key, digest=checksum)
            Activity.objects.create(actor=request.user.username, description=f'Fabric saved · {item.name}')
        stored = []
        return JsonResponse({'message': 'Fabric saved', 'id': item.pk})
    except PermissionDenied as error:
        return JsonResponse({'error': str(error)}, status=403)
    except ValidationError as error:
        return JsonResponse({'error': ' '.join(error.messages)}, status=400)
    except (ValueError, TypeError, KeyError, IntegrityError, FabricColor.DoesNotExist):
        return JsonResponse({'error': 'Invalid upload. Refresh and try again.'}, status=400)
    finally:
        for storage, path in stored:
            storage.delete(path)


@require_GET
@api_auth
def download(request, photo_id):
    try:
        photo = FabricPhoto.objects.get(pk=photo_id)
        response = FileResponse(photo.file.open('rb'), content_type='image/jpeg')
        response['Cache-Control'] = 'private, no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        response['Content-Security-Policy'] = "default-src 'none'; sandbox"
        return response
    except (FabricPhoto.DoesNotExist, FileNotFoundError):
        return JsonResponse({'error': 'Photo unavailable.'}, status=404)
