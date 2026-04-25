from django.db import models


class Governorate(models.Model):
    name_en = models.CharField(max_length=64)
    name_ar = models.CharField(max_length=64, blank=True, default="")
    geojson = models.JSONField(default=dict, blank=True)
    centroid_lat = models.FloatField(default=31.95)
    centroid_lng = models.FloatField(default=35.93)

    def __str__(self):
        return self.name_en


class HospitalReadinessSnapshot(models.Model):
    hospital = models.ForeignKey("accounts.Hospital", on_delete=models.CASCADE, related_name="snapshots")
    icu_beds_available = models.IntegerField(default=0)
    surgical_team_available = models.BooleanField(default=False)
    blood_supply = models.JSONField(default=dict, blank=True)
    captured_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-captured_at"]


class OrganUtilizationStat(models.Model):
    period_month = models.CharField(max_length=7)  # 'YYYY-MM'
    expired_count = models.IntegerField(default=0)
    family_refused_count = models.IntegerField(default=0)
    unsuitable_count = models.IntegerField(default=0)
    no_match_count = models.IntegerField(default=0)

    class Meta:
        ordering = ["period_month"]
        unique_together = ("period_month",)


class WaitingListMortality(models.Model):
    period_month = models.CharField(max_length=7)
    organ = models.CharField(max_length=16)
    deaths_count = models.IntegerField(default=0)
    avg_wait_days = models.IntegerField(default=0)

    class Meta:
        ordering = ["period_month"]


class OutbreakAlert(models.Model):
    governorate = models.ForeignKey(Governorate, on_delete=models.CASCADE, related_name="outbreaks")
    disease = models.CharField(max_length=64)
    severity = models.CharField(max_length=16, default="moderate")
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    transplant_relevance_note = models.TextField(blank=True, default="")
