"""Idempotent seed of the 12 verified Jordanian transplant hospitals.

Round-2 spec replaces the placeholder hospital rows with this verified list.
The command upserts by ``name_en`` so it is safe to re-run. Existing
hospitals not in the spec list are preserved by reassigning any staff they
own to the first hospital in the new list (King Hussein Medical Center)
before deleting the row, so no FK is left dangling.
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.accounts.models import Hospital, User


# Verified list — do not add others (see Round 2 spec, Part 1).
HOSPITALS = [
    # ── MILITARY ──────────────────────────────────────────────────────────
    {
        "name_en": (
            "King Hussein Medical Center — "
            "Prince Hussein Center for Urology and Organ Transplant"
        ),
        "name_ar": (
            "مدينة الحسين الطبية — "
            "مركز الأمير حسين لجراحة المسالك البولية وزراعة الأعضاء"
        ),
        "governorate": "Amman",
        "city": "Amman",
        "sector": "military",
        "is_transplant_authorized": True,
        "organs_authorized": ["kidney", "liver", "cornea", "bone_marrow"],
        "heart_program_active": False,
        "lat": 31.9772,
        "lng": 35.8294,
        "needs_verification": False,
    },
    {
        "name_en": "Queen Rania Al Abdullah Hospital for Children (RMS)",
        "name_ar": "مستشفى الملكة رانيا العبدالله للأطفال",
        "governorate": "Amman",
        "city": "Amman",
        "sector": "military",
        "is_transplant_authorized": True,
        "organs_authorized": ["kidney", "bone_marrow"],
        "heart_program_active": False,
        "lat": 31.9772,
        "lng": 35.8294,
        "needs_verification": False,
    },

    # ── UNIVERSITY ────────────────────────────────────────────────────────
    {
        "name_en": "Jordan University Hospital",
        "name_ar": "مستشفى الجامعة الأردنية",
        "governorate": "Amman",
        "city": "Amman",
        "sector": "university",
        "is_transplant_authorized": True,
        "organs_authorized": ["kidney", "cornea", "bone_marrow"],
        "heart_program_active": False,
        "lat": 31.9929,
        "lng": 35.8736,
        "needs_verification": False,
    },
    {
        "name_en": "King Abdullah University Hospital",
        "name_ar": "مستشفى الملك المؤسس عبدالله الجامعي",
        "governorate": "Irbid",
        "city": "Ar Ramtha",
        "sector": "university",
        "is_transplant_authorized": True,
        "organs_authorized": ["kidney", "cornea"],
        "heart_program_active": False,
        "lat": 32.5470,
        "lng": 35.9700,
        "needs_verification": False,
    },

    # ── MOH PUBLIC ────────────────────────────────────────────────────────
    {
        "name_en": "Prince Hamzah Hospital",
        "name_ar": "مستشفى الأمير حمزة",
        "governorate": "Amman",
        "city": "Amman",
        "sector": "public",
        "is_transplant_authorized": True,
        "organs_authorized": ["kidney", "cornea"],
        "heart_program_active": False,
        "lat": 31.9844,
        "lng": 35.9361,
        "needs_verification": False,
    },
    {
        "name_en": "Al-Bashir Hospital",
        "name_ar": "مستشفى البشير",
        "governorate": "Amman",
        "city": "Amman",
        "sector": "public",
        "is_transplant_authorized": True,
        "organs_authorized": ["kidney", "cornea"],
        "heart_program_active": False,
        "lat": 31.9430,
        "lng": 35.9380,
        "needs_verification": False,
    },

    # ── PRIVATE ───────────────────────────────────────────────────────────
    {
        "name_en": "The Specialty Hospital",
        "name_ar": "المستشفى التخصصي",
        "governorate": "Amman",
        "city": "Amman",
        "sector": "private",
        "is_transplant_authorized": True,
        "organs_authorized": ["kidney", "cornea"],
        "heart_program_active": False,
        "lat": 31.9750,
        "lng": 35.9050,
        "needs_verification": False,
    },
    {
        "name_en": "Jordan Hospital",
        "name_ar": "مستشفى الأردن",
        "governorate": "Amman",
        "city": "Amman",
        "sector": "private",
        "is_transplant_authorized": True,
        "organs_authorized": ["kidney", "liver", "cornea"],
        "heart_program_active": False,
        "lat": 31.9520,
        "lng": 35.9230,
        "needs_verification": False,
    },
    {
        "name_en": "Arab Medical Center",
        "name_ar": "المركز العربي الطبي",
        "governorate": "Amman",
        "city": "Amman",
        "sector": "private",
        "is_transplant_authorized": True,
        "organs_authorized": ["kidney", "cornea", "bone_marrow"],
        "heart_program_active": False,
        "lat": 31.9554,
        "lng": 35.8730,
        "needs_verification": False,
    },
    {
        "name_en": "Istishari Hospital",
        "name_ar": "المستشفى الاستشاري",
        "governorate": "Amman",
        "city": "Amman",
        "sector": "private",
        "is_transplant_authorized": True,
        "organs_authorized": ["kidney", "cornea"],
        "heart_program_active": False,
        "lat": 31.9710,
        "lng": 35.8740,
        "needs_verification": False,
    },
    {
        "name_en": "Abdali Hospital",
        "name_ar": "مستشفى العبدلي",
        "governorate": "Amman",
        "city": "Amman",
        "sector": "private",
        "is_transplant_authorized": True,
        "organs_authorized": ["kidney", "cornea"],
        "heart_program_active": False,
        "lat": 31.9560,
        "lng": 35.9080,
        "needs_verification": False,
    },
    {
        "name_en": "Al-Khalidi Hospital and Medical Center",
        "name_ar": "مستشفى الخالدي",
        "governorate": "Amman",
        "city": "Amman",
        "sector": "private",
        "is_transplant_authorized": True,
        "organs_authorized": ["kidney", "cornea"],
        "heart_program_active": False,
        "lat": 31.9650,
        "lng": 35.8970,
        "needs_verification": True,
    },
]


# Old placeholder names from Round 1 → new spec name (for in-place upgrade
# that preserves staff FK relationships).
RENAMES = {
    "King Hussein Medical Center": (
        "King Hussein Medical Center — "
        "Prince Hussein Center for Urology and Organ Transplant"
    ),
    # JUH and KAUH names match the new spec verbatim, so no rename needed.
}


class Command(BaseCommand):
    help = "Seed the 12 verified Jordanian transplant hospitals (idempotent)."

    @transaction.atomic
    def handle(self, *args, **options):
        new_names = {h["name_en"] for h in HOSPITALS}

        # Step 1: upgrade legacy names so the upsert below matches them.
        for old_name, new_name in RENAMES.items():
            qs = Hospital.objects.filter(name_en=old_name)
            if qs.exists() and not Hospital.objects.filter(name_en=new_name).exists():
                qs.update(name_en=new_name)
                self.stdout.write(self.style.WARNING(
                    f"  renamed: {old_name!r} → {new_name!r}"
                ))

        # Step 2: upsert every hospital from the verified list.
        created, updated = 0, 0
        for spec in HOSPITALS:
            obj, was_created = Hospital.objects.update_or_create(
                name_en=spec["name_en"],
                defaults={
                    k: v for k, v in spec.items() if k != "name_en"
                },
            )
            if was_created:
                created += 1
                self.stdout.write(self.style.SUCCESS(f"  created: {obj.name_en}"))
            else:
                updated += 1

        # Step 3: reassign orphan staff and delete hospitals not in the new
        # list. Anchor = first hospital in the verified list (KHMC).
        anchor = Hospital.objects.get(name_en=HOSPITALS[0]["name_en"])
        obsolete = Hospital.objects.exclude(name_en__in=new_names)
        reassigned = 0
        deleted = 0
        for old in obsolete:
            moved = User.objects.filter(hospital=old).update(hospital=anchor)
            reassigned += moved
            old.delete()
            deleted += 1
            self.stdout.write(self.style.WARNING(
                f"  removed obsolete hospital: {old.name_en} "
                f"(reassigned {moved} staff → {anchor.name_en})"
            ))

        # Step 4: ensure no staff have hospital=NULL (round-robin into list).
        anchor_pool = list(Hospital.objects.filter(name_en__in=new_names).order_by("id"))
        rescued = 0
        from apps.accounts.models import HOSPITAL_STAFF_ROLES
        orphans = User.objects.filter(
            hospital__isnull=True, role__in=HOSPITAL_STAFF_ROLES
        )
        for i, u in enumerate(orphans):
            u.hospital = anchor_pool[i % len(anchor_pool)]
            u.save(update_fields=["hospital"])
            rescued += 1

        self.stdout.write(self.style.SUCCESS(
            f"\n  ✓ {created} created, {updated} updated, {deleted} obsolete deleted, "
            f"{reassigned} staff reassigned, {rescued} orphans rescued."
        ))
        total = Hospital.objects.count()
        self.stdout.write(self.style.SUCCESS(f"  total hospitals in DB: {total}"))
