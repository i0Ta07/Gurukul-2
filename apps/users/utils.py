
import secrets,asyncio
from typing import List, Literal
from django.core.signing import TimestampSigner, SignatureExpired, BadSignature
from django.template.loader import render_to_string
from channels.layers import get_channel_layer
# Base 64 encoding 
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.utils.encoding import force_bytes, force_str
from django.db.models import Count
from apps.classes.models import ClassMembership, Classroom
from apps.orgs.utils import get_invitation_count_key
from apps.users.models import Notification
from django.core.cache import cache

def get_register_token_key(token):
    return f'register:token:{token}'

def get_hex_token(length:int = 32):
    "Generates a 32 hexa-decimal token"
    return secrets.token_hex(length)

def encode_user_id(user_id: int) -> str:
    """Converts an integer user_id to a URL-safe base64 string."""
    return urlsafe_base64_encode(force_bytes(user_id))

def decode_user_id(encoded_id: str) -> int:
    """Decodes a URL-safe base64 string back to an integer user_id."""
    return int(force_str(urlsafe_base64_decode(encoded_id)))

# Use the old email as salt
def _get_signer(salt):
    """
    Same as django, we will use a changing field to invalidate the link after one use, such as email. 
    When changing email we will use the old email as salt.
    """
    return TimestampSigner(salt=salt)

def sign_str(unsigned:str,salt:str):
    signer = _get_signer(salt=salt)
    value = signer.sign(unsigned)
    return value

def unsign_str(signed:str,salt:str,max_age= 300):
    signer = _get_signer(salt=salt)
    try:
        value = signer.unsign(signed,max_age=max_age)
    except (SignatureExpired, BadSignature):
        return False
    return value

def get_changeEmail_key(user_id):
    return f'change_email:user:{user_id}'

def get_user_online_key(user_id):
    return f"users:online:{user_id}"

def get_notification_count_key(user_id):
    return f"users:{user_id}:notification-count"

async def create_notifications(users_id,body:str,url_path:str):
    """Create Notification objects."""
    notifications = [Notification(user_id=id, body=body,url_path = url_path) for id in users_id]
    await Notification.objects.abulk_create(notifications,50)
    
# have to implement batching if users_id is larger
async def send_notifications(users_id:List,body:str,url_path:str,code:Literal["info","error","success","warning"] = "info"):
    """Sends the notification to user's notification channel layer."""
    sends = []
    notification = render_to_string(template_name = "users/notifications/partials/notification.html",context={'notification':{'body':body,'code':code,'url_path':url_path}})
    channel_layer = get_channel_layer()

    for id in users_id:
        sends.append(
            channel_layer.group_send(
                f"user_notifications_{id}",
                {
                    "type":"sse",
                    "event_name": "notification-messages",
                    "html": notification.replace('\n','')
                }
            )
        )
    await asyncio.gather(*sends)

async def update_notification_icon(users_id:List):
    """Sends the updated count icon over the user's channel layer and update cache value too."""
    channel_layer = get_channel_layer()
    sends = []
    counts = Notification.objects.filter(
        user_id__in = users_id,is_seen = False
    ).values("user_id").annotate(count = Count("id"))

    async for obj in counts: # create async for because of lazy evaluation of acount(); for is synchronous natively
        notification_icon = render_to_string(template_name="users/notifications/partials/notification_icon.html",context={"notification_count":obj['count']})
        sends.append(
            channel_layer.group_send(
                f"user_notifications_{obj['user_id']}",
                {
                    "type":"sse",
                    "event_name": "notification-count",
                    "html": notification_icon.replace('\n','')
                }
            )
        )
        key = get_notification_count_key(obj['user_id'])
        cur_count = await cache.aget(key,None)
        if cur_count is not None and cur_count != obj["count"]:
            await cache.aset(key,obj['count'])
    await asyncio.gather(*sends)

async def create_send_notification_and_update_icon(users_id:List,body:str,url_path:str,code:Literal["info","error","success","warning"] = "info"):
    await create_notifications(users_id=users_id,body=body,url_path=url_path)
    await asyncio.gather(send_notifications(users_id=users_id,body=body,url_path=url_path,code=code),update_notification_icon(users_id=users_id),return_exceptions=True)

async def clean_redis_keys(user_id):
    """Delete online user key, notification count key, invitation count key from redis"""
    key1 = get_user_online_key(user_id=user_id)
    key2 = get_notification_count_key(user_id=user_id)
    key3= get_invitation_count_key(user_id=user_id)
    await cache.adelete_many([key1,key2,key3])

async def set_notification_icon_count_to_zero(user_id):
    """ Update the cache notification count to zero and update the notification icon count to zero. """
    notification_icon = render_to_string(template_name="users/notifications/partials/notification_icon.html",context={"notification_count":0})
    channel_layer = get_channel_layer()
    await channel_layer.group_send(
        f"user_notifications_{user_id}",
        {
            "type":"sse",
            "event_name": "notification-count",
            "html": notification_icon.replace('\n','')
        }
    )
    key = get_notification_count_key(user_id=user_id)
    await cache.aset(key,0,900)

def get_classroom_users_ids(classroom:Classroom,current_user_id:int) -> List[int]:
    users_id = list(ClassMembership.objects.filter(classroom_id = classroom.id,status = ClassMembership.Status.ACCEPTED).values_list('user_id',flat=True))
    users_id.append(classroom.owner_id) # Add owner
    try:
        users_id.remove(current_user_id)
    except ValueError:
        pass  # remove current user
    return users_id