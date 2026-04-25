from django.db import models


class SuitabilityAssessment(models.Model):
    donor = models.ForeignKey("coordination.Donor", on_delete=models.CASCADE, related_name="suitability_runs")
    organ = models.CharField(max_length=16)
    score = models.FloatField()
    key_factors = models.JSONField(default=list, blank=True)
    recommendation = models.TextField(blank=True, default="")
    generated_at = models.DateTimeField(auto_now_add=True)


class RecipientRiskAssessment(models.Model):
    recipient_patient = models.ForeignKey("patients.Patient", on_delete=models.CASCADE, related_name="risk_runs")
    predicted_1yr_survival = models.FloatField()
    predicted_5yr_survival = models.FloatField()
    risk_factors = models.JSONField(default=list, blank=True)
    monitoring_recommendation = models.TextField(blank=True, default="")
    generated_at = models.DateTimeField(auto_now_add=True)


class DrugInteractionCheck(models.Model):
    recipient_patient = models.ForeignKey("patients.Patient", on_delete=models.CASCADE, related_name="drug_checks")
    candidate_drug = models.CharField(max_length=128)
    interactions = models.JSONField(default=list, blank=True)
    severity = models.CharField(max_length=16, default="moderate")
    alternative_suggestion = models.CharField(max_length=256, blank=True, default="")
    generated_at = models.DateTimeField(auto_now_add=True)
