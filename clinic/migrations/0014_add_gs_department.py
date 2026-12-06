from django.db import migrations


def add_gs(apps, schema_editor):
    """수술팀 처방용 진료과 GS(일반외과) - 이미 있으면 그대로 둔다"""
    Department = apps.get_model('clinic', 'Department')
    Department.objects.get_or_create(name='GS')


class Migration(migrations.Migration):

    dependencies = [
        ('clinic', '0013_surgeryrecord'),
    ]

    # 되돌릴 때는 GS를 지우지 않는다 (이미 처방에 쓰였을 수 있음)
    operations = [
        migrations.RunPython(add_gs, migrations.RunPython.noop),
    ]
