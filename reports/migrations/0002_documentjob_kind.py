from django.db import migrations, models


def backfill_kind(apps, schema_editor):
    DocumentJob = apps.get_model("reports", "DocumentJob")
    Certificate = apps.get_model("reports", "Certificate")
    db_alias = schema_editor.connection.alias
    certificate_job_ids = (
        Certificate.objects.using(db_alias)
        .exclude(job_id__isnull=True)
        .values_list("job_id", flat=True)
    )
    DocumentJob.objects.using(db_alias).filter(id__in=certificate_job_ids).update(kind="certificado")


class Migration(migrations.Migration):

    dependencies = [
        ("reports", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="documentjob",
            name="kind",
            field=models.CharField(
                choices=[("reporte", "reporte"), ("certificado", "certificado")],
                default="reporte",
                max_length=12,
            ),
        ),
        migrations.RunPython(backfill_kind, reverse_code=migrations.RunPython.noop),
    ]
