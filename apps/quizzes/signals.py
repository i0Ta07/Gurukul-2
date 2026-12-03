from django.db.models.signals import post_delete
from django.dispatch import receiver
from apps.quizzes.models import Question

@receiver(signal=post_delete,sender=Question)
def delete_question_image(sender, instance:Question, **kwargs):
    if instance.image:
        instance.image.delete(save=False)