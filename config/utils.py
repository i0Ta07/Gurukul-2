from django.db.models import QuerySet
from django.shortcuts import redirect
from django.contrib import messages
from typing import Literal
from django.http import HttpResponse
from django.urls import reverse
from django.template.loader import render_to_string
from config.tasks import send_email_task
import qrcode,json,secrets
from io import BytesIO
from django.core.files.base import ContentFile
from django.contrib.sites.shortcuts import get_current_site
from django.db.models import Case, When, Value, BooleanField
from django.utils import timezone
from datetime import timedelta
from django.shortcuts import render
from django.core.exceptions import ValidationError
from django.template.defaultfilters import filesizeformat

# Session
from apps.users.models import CustomSession
from django.contrib.auth import logout

def create_message_and_redirect(request, message: str, url: str, url_kwargs:dict|None = None, code: Literal['info', 'success', 'error', 'warning'] = 'error'):
    """Create the message and redirects to the given URL."""
    getattr(messages, code)(request, message)
    target = reverse(url, kwargs=url_kwargs or {})

    if request.htmx:
        response = HttpResponse(status=200)
        response["HX-Redirect"] = target # need absoulete URL hence using reverse
        return response

    return redirect(target)


def send_email(email_template_name:str,subject:str, receiver:list[str], context:dict,html_email_template_name:str = None):
    """
    Adds the send_email task to redis task queue for async compatibility. Celery worker takes the async task from the 
    message broker queue i.e. Redis and finishes them. Function is used to send reset or register emails asynchronously.
    """
    text_content = render_to_string(
        email_template_name,
        context=context,
    )

    html_content = None

    if html_email_template_name:
        html_content = render_to_string(
            html_email_template_name,
            context=context,
        )

    send_email_task.delay(subject, text_content, receiver, html_content,)

def logout_user_from_all_devices(request, user):
    """
    Instantly deletes all active sessions for the user at the database level.
    """
    # Flush all sessions stored in database for the current user
    CustomSession.objects.filter(user_id=user.id).delete()
    
    # Clear the cookie/session for the current request context
    logout(request)

def create_qr_code(text: str):
    qr = qrcode.QRCode(
        box_size=10,
        border=4,
    )

    qr.add_data(text)
    qr.make(fit=True)

    img = qr.make_image(fill_color="black", back_color="white")

    buffer = BytesIO() # Write the file to memory
    img.save(buffer, format="PNG")
    buffer.seek(0)

    # Returns a in-memory file as if it was saved in physical memory.
    # FileField/ImageField needs physical files.
    return ContentFile(buffer.getvalue(), name="qr_code.png")

def get_website_context(request,token:str | None = None):
    context = {
        'domain':get_current_site(request).domain,
        'protocol':'https' if request.is_secure() else 'http'        
    }
    if token:
        context['token'] = token

    return context

def annotate_is_editable(queryset:QuerySet,minutes:int):
    """Annotate the queryset with is_editable based on created_at """
    return queryset.annotate(
        is_editable=Case(
                When(
                    created_at__gte=timezone.now() - timedelta(minutes=minutes),
                    then=Value(True),
                ),
                default=Value(False),
                output_field=BooleanField(),
            )
        )

def htmx_redirect(response:HttpResponse,redirect_url:str,swap_method:str,target_element:str):
    # Django HTTP response headers must be strings.
    response['HX-Location'] = json.dumps({
        'path': redirect_url,
        'swap': swap_method,
        'target': target_element,
        'push': False
    })
    return response

def render_message_to_page(request):
    """From a modal if you want to render the message in the main page."""
    response = render(request,"partials/messages.html")
    response["HX-Retarget"] = "#page-container" 
    response["HX-Reswap"] = "beforeend"
    return response

def render_template_inside_modal(request,template_name,context):
    """Change the htmx target and swap to modal to render error after a successful POST."""
    response = render(
        request,
        template_name,
        context,
    )
    response["HX-Retarget"] = "#modal_container" 
    response["HX-Reswap"] = "innerHTML" 
    return response

def clean_file_size(file,max_size:float):
    """max_size in megabytes"""
    max_size = max_size * 1024 * 1024 
    if file.size > max_size:
        raise ValidationError(
            f"File too large. Size must not exceed {filesizeformat(max_size)}."
            f"Current size is {filesizeformat(file.size)}."
        )

def generate_numeric_otp(length=6):
    """Generates a secure, unpredictable numeric string"""
    digits = "0123456789"
    otp = "".join(secrets.choice(digits) for _ in range(length))
    return otp