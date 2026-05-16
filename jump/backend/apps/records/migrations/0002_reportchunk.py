from django.db import migrations, models
import django.db.models.deletion
from pgvector.django import VectorField


class Migration(migrations.Migration):

    dependencies = [
        ("records", "0001_initial"),
    ]

    operations = [
        # 1. Enable the pgvector extension on the database.
        migrations.RunSQL(
            "CREATE EXTENSION IF NOT EXISTS vector;",
            "DROP EXTENSION IF EXISTS vector;",
        ),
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
        # 3. Create the ReportChunk table with a 768-dim vector column.
        migrations.CreateModel(
            name="ReportChunk",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False)),
                ("chunk_index", models.IntegerField(default=0)),
                ("text", models.TextField()),
                ("embedding", VectorField(dimensions=768)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("document", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="chunks",
                    to="records.document",
                )),
            ],
            options={"ordering": ["chunk_index"]},
        ),
        # 4. Build an HNSW cosine index for fast top-K retrieval.
        migrations.RunSQL(
            "CREATE INDEX IF NOT EXISTS reportchunk_embedding_hnsw "
            "ON records_reportchunk USING hnsw (embedding vector_cosine_ops);",
            "DROP INDEX IF EXISTS reportchunk_embedding_hnsw;",
        ),
    ]
