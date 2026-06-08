from django.db import migrations, models
import django.db.models.deletion


def enable_vector_extension(apps, schema_editor):
    conn = schema_editor.connection
    # CREATE EXTENSION must run outside a transaction; use autocommit mode.
    old_autocommit = conn.connection.autocommit
    try:
        conn.connection.autocommit = True
        with conn.connection.cursor() as cursor:
            try:
                cursor.execute("CREATE EXTENSION IF NOT EXISTS vector;")
            except Exception:
                pass  # pgvector not installed on this server — RAG feature disabled
    finally:
        conn.connection.autocommit = old_autocommit


def disable_vector_extension(apps, schema_editor):
    conn = schema_editor.connection
    old_autocommit = conn.connection.autocommit
    try:
        conn.connection.autocommit = True
        with conn.connection.cursor() as cursor:
            try:
                cursor.execute("DROP EXTENSION IF EXISTS vector;")
            except Exception:
                pass
    finally:
        conn.connection.autocommit = old_autocommit


def create_hnsw_index(apps, schema_editor):
    try:
        schema_editor.execute(
            "CREATE INDEX IF NOT EXISTS reportchunk_embedding_hnsw "
            "ON records_reportchunk USING hnsw (embedding_json vector_cosine_ops);"
        )
    except Exception:
        pass  # pgvector not available — index skipped


def drop_hnsw_index(apps, schema_editor):
    try:
        schema_editor.execute("DROP INDEX IF EXISTS reportchunk_embedding_hnsw;")
    except Exception:
        pass


class Migration(migrations.Migration):
    # atomic=False so a failed CREATE EXTENSION doesn't poison the transaction
    # for the remaining operations.
    atomic = False

    dependencies = [
        ("records", "0001_initial"),
    ]

    operations = [
        # 1. Enable the pgvector extension (no-op if not installed on this server).
        migrations.RunPython(enable_vector_extension, disable_vector_extension),

        # 2. Add Document.raw_text and Document.organ_focus.
        migrations.AddField(
            model_name="document",
            name="raw_text",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="document",
            name="organ_focus",
            field=models.CharField(
                max_length=16,
                choices=[("kidney", "Kidney"), ("liver", "Liver"), ("other", "Other")],
                default="other",
                blank=True,
            ),
        ),

        # 3. Create the ReportChunk table with a JSONField fallback for the
        #    embedding column when pgvector is not available.
        migrations.CreateModel(
            name="ReportChunk",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False)),
                ("chunk_index", models.IntegerField(default=0)),
                ("text", models.TextField()),
                ("embedding_json", models.JSONField(null=True, blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("document", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="chunks",
                    to="records.document",
                )),
            ],
            options={"ordering": ["chunk_index"]},
        ),

        # 4. HNSW index — silently skipped when pgvector is not present.
        migrations.RunPython(create_hnsw_index, drop_hnsw_index),
    ]
