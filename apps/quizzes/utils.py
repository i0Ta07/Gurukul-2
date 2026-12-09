from apps.quizzes.models import Quiz, Section
from django.db.models import Sum

def get_quiz_total_marks(quiz_id:int):
    result = Section.objects.filter(quiz_id=quiz_id).aggregate(total=Sum('total_marks'))
    if result['total'] is not None:
        return result['total']