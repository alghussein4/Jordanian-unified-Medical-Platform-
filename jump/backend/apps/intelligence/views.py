import json
import time
import urllib.parse
import urllib.request

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.patients.models import Patient

from .models import SuitabilityAssessment, RecipientRiskAssessment, DrugInteractionCheck


SUITABILITY_TABLE = {
    "kidney": (0.88, ["eGFR 45 mL/min", "Creatinine 1.4 mg/dL", "No acute injury"], "Suitable for transplant. Cross-match and HLA typing recommended."),
    "liver":  (0.91, ["ALT 38 U/L", "Bilirubin 0.9 mg/dL", "No steatosis"], "Suitable for transplant. Standard cold ischaemia time protocols apply."),
}


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def suitability(request):
    donor_id = request.data.get("donor_id")
    organ = request.data.get("organ", "kidney")
    time.sleep(1)
    score, factors, rec = SUITABILITY_TABLE.get(organ, (0.5, ["Insufficient data"], "Manual review required."))
    if donor_id:
        try:
            SuitabilityAssessment.objects.create(
                donor_id=donor_id, organ=organ, score=score,
                key_factors=factors, recommendation=rec,
            )
        except Exception:
            pass
    return Response({
        "donor_id": donor_id,
        "organ": organ,
        "score": score,
        "key_factors": factors,
        "recommendation": rec,
    })


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def recipient_risk(request):
    rid = request.data.get("recipient_patient_id")
    time.sleep(1)
    payload = {
        "recipient_patient_id": rid,
        "predicted_1yr_survival": 0.91,
        "predicted_5yr_survival": 0.74,
        "risk_factors": [
            "Mild diabetes mellitus type II",
            "BMI 31 (overweight)",
            "Previous CMV exposure",
        ],
        "monitoring_recommendation": "CNI trough levels weekly for 3 months, monthly CMV PCR for 6 months.",
    }
    if rid:
        try:
            RecipientRiskAssessment.objects.create(
                recipient_patient_id=rid,
                predicted_1yr_survival=payload["predicted_1yr_survival"],
                predicted_5yr_survival=payload["predicted_5yr_survival"],
                risk_factors=payload["risk_factors"],
                monitoring_recommendation=payload["monitoring_recommendation"],
            )
        except Exception:
            pass
    return Response(payload)


# Common immunosuppressants we always check the candidate drug against.
TRANSPLANT_DRUGS = ["tacrolimus", "cyclosporine", "mycophenolate", "sirolimus", "everolimus", "prednisone"]


# Whitelist of recognised medications (transplant immunosuppressants + common
# concomitant drugs). Input must match one of these exactly or within an
# edit-distance of 2 before we return any interaction data.
DRUG_WHITELIST = {
    # Immunosuppressants
    "tacrolimus", "cyclosporine", "ciclosporin", "mycophenolate",
    "mycophenolate mofetil", "mycophenolic acid", "prednisone", "prednisolone",
    "methylprednisolone", "azathioprine", "sirolimus", "everolimus",
    "basiliximab", "daclizumab", "okt3", "muromonab", "belatacept",
    "antithymocyte globulin", "rituximab", "alemtuzumab",
    # Anticoagulants / antiplatelets
    "warfarin", "aspirin", "heparin", "enoxaparin", "dalteparin",
    "clopidogrel", "rivaroxaban", "apixaban", "dabigatran", "ticagrelor",
    # Cardiovascular
    "amlodipine", "nifedipine", "felodipine", "atorvastatin", "rosuvastatin",
    "simvastatin", "pravastatin", "lisinopril", "enalapril", "ramipril",
    "losartan", "valsartan", "candesartan", "metoprolol", "bisoprolol",
    "carvedilol", "atenolol", "propranolol", "diltiazem", "verapamil",
    "digoxin", "amiodarone", "hydralazine", "isosorbide", "nitroglycerin",
    "clonidine", "doxazosin",
    # Diuretics
    "furosemide", "bumetanide", "torsemide", "spironolactone", "eplerenone",
    "hydrochlorothiazide", "chlorthalidone", "indapamide", "metolazone",
    # Diabetes
    "metformin", "insulin", "glibenclamide", "gliclazide", "glipizide",
    "sitagliptin", "linagliptin", "empagliflozin", "dapagliflozin",
    "pioglitazone", "repaglinide",
    # Antibiotics
    "amoxicillin", "amoxicillin-clavulanate", "ampicillin", "penicillin",
    "ciprofloxacin", "levofloxacin", "moxifloxacin", "trimethoprim",
    "sulfamethoxazole", "cotrimoxazole", "clarithromycin", "erythromycin",
    "azithromycin", "doxycycline", "vancomycin", "linezolid", "meropenem",
    "imipenem", "ceftriaxone", "cefuroxime", "cefepime", "gentamicin",
    "amikacin", "metronidazole", "clindamycin", "rifampin", "rifampicin",
    "isoniazid", "ethambutol", "pyrazinamide", "nitrofurantoin",
    # Antifungals
    "fluconazole", "voriconazole", "posaconazole", "itraconazole",
    "ketoconazole", "caspofungin", "micafungin", "amphotericin", "nystatin",
    # Antivirals
    "ganciclovir", "valganciclovir", "acyclovir", "valacyclovir",
    "oseltamivir", "tenofovir", "entecavir", "lamivudine", "ribavirin",
    "sofosbuvir", "remdesivir", "letermovir",
    # GI
    "omeprazole", "pantoprazole", "esomeprazole", "lansoprazole",
    "ranitidine", "famotidine", "ondansetron", "metoclopramide",
    "lactulose", "rifaximin", "loperamide",
    # Pain / neuro
    "paracetamol", "acetaminophen", "ibuprofen", "naproxen", "diclofenac",
    "tramadol", "morphine", "fentanyl", "oxycodone", "gabapentin",
    "pregabalin", "phenytoin", "carbamazepine", "valproate", "levetiracetam",
    "lamotrigine", "amitriptyline", "sertraline", "fluoxetine", "escitalopram",
    "diazepam", "lorazepam", "haloperidol", "quetiapine",
    # Misc
    "levothyroxine", "allopurinol", "colchicine", "calcium carbonate",
    "cholecalciferol", "ferrous sulfate", "erythropoietin", "darbepoetin",
    "filgrastim", "sevelamer", "cinacalcet", "midodrine", "octreotide",
    "albumin", "salbutamol", "montelukast", "cetirizine", "loratadine",
}


def _edit_distance(a, b):
    """Levenshtein distance with early exit at >2 (we only care about ≤2)."""
    if abs(len(a) - len(b)) > 2:
        return 3
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(
                prev[j] + 1,
                cur[j - 1] + 1,
                prev[j - 1] + (ca != cb),
            ))
        prev = cur
        if min(prev) > 2:  # whole row already exceeds threshold
            return 3
    return prev[-1]


def _recognize_drug(name):
    """Return the canonical whitelist drug for ``name`` or None."""
    norm = " ".join(name.lower().split())
    if not norm:
        return None
    if norm in DRUG_WHITELIST:
        return norm
    for known in DRUG_WHITELIST:
        if _edit_distance(norm, known) <= 2:
            return known
    return None


def _med_base_name(med):
    """Pull the drug name out of a free-text medication string.

    ``current_medications`` entries look like ``"Tacrolimus 2mg BID"``; we only
    want the leading drug token (``"tacrolimus"``) for interaction matching.
    """
    if not med:
        return ""
    token = str(med).strip().split()
    return token[0].lower() if token else ""


def _openfda_query(drug, check_against):
    """Hit the public openFDA drug-label endpoint and pull interaction text.

    ``check_against`` is the list of lower-cased drug names to scan the label's
    interaction section for (the recipient's current medications plus the common
    transplant immunosuppressants).

    Returns ``(interactions, source, error)`` where ``interactions`` is a
    list of ``{drug, interaction}`` dicts. Falls back to an empty list if
    openFDA is unreachable or rate-limits us.
    """
    if not drug:
        return [], "openFDA", "No drug provided."
    q = urllib.parse.quote(f'openfda.generic_name:"{drug}" OR openfda.brand_name:"{drug}"')
    url = f"https://api.fda.gov/drug/label.json?search={q}&limit=1"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "JUMP-Jordan/1.0"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # pragma: no cover — network errors handled gracefully
        return [], "openFDA (unreachable)", str(exc)

    results = data.get("results") or []
    if not results:
        return [], "openFDA", "No label found for this drug."

    label = results[0]
    interaction_text = " ".join(label.get("drug_interactions", []) or []).lower()
    if not interaction_text:
        return [], "openFDA", None

    out = []
    seen = set()
    for tx in check_against:
        if not tx or tx in seen:
            continue
        if tx in interaction_text:
            seen.add(tx)
            # extract a short surrounding sentence so the UI shows context
            idx = interaction_text.find(tx)
            start = max(0, idx - 120)
            end = min(len(interaction_text), idx + 200)
            snippet = interaction_text[start:end].strip().capitalize()
            out.append({
                "drug": tx.capitalize(),
                "interaction": snippet[:280] + ("…" if len(snippet) > 280 else ""),
            })
    return out, "openFDA", None


def _scoped_patient(user, rid):
    """Return the patient ``rid`` only if ``user`` is allowed to see it.

    Mirrors ``PatientViewSet`` scoping: MOH sees all, hospital staff see only
    their own hospital's patients. Returns None when out of scope or missing.
    """
    if not rid:
        return None
    qs = Patient.objects.all()
    if getattr(user, "role", None) != "MOH":
        if not getattr(user, "hospital_id", None):
            return None
        qs = qs.filter(hospital_id=user.hospital_id)
    return qs.filter(id=rid).first()


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def drug_interaction(request):
    rid = request.data.get("recipient_patient_id")
    drug = (request.data.get("candidate_drug") or "").strip()

    canonical = _recognize_drug(drug)
    if canonical is None:
        return Response(
            {"error": "Drug not recognized — please verify the medication name"},
            status=400,
        )

    # Pull the recipient's current medications (hospital-scoped) so we can check
    # the candidate drug against what the patient is actually taking, not just
    # the generic transplant immunosuppressant list. A supplied recipient id is
    # never trusted: if it does not resolve within the caller's scope we reject
    # the request rather than processing or persisting against it.
    patient = _scoped_patient(request.user, rid)
    if rid and patient is None:
        return Response(
            {"error": "Recipient patient not found or not in your scope."},
            status=404,
        )
    current_medications = list(patient.current_medications or []) if patient else []
    med_base_names = [_med_base_name(m) for m in current_medications]
    check_against = list(dict.fromkeys([n for n in med_base_names if n] + TRANSPLANT_DRUGS))

    interactions, source, err = _openfda_query(canonical, check_against)
    # Which of the recipient's own medications were flagged.
    flagged_meds = [
        med for med, base in zip(current_medications, med_base_names)
        if base and any(base == it["drug"].lower() for it in interactions)
    ]
    if interactions:
        # If openFDA flagged any interaction with the recipient's medications or
        # a transplant immunosuppressant, treat as 'high' until a finer severity
        # model is in place.
        severity = "high"
        if flagged_meds:
            alternative = (
                "Consult the recipient's transplant pharmacist. openFDA flagged a "
                "possible interaction with the recipient's current medication(s): "
                + ", ".join(flagged_meds)
                + ". Consider an alternative agent if clinically equivalent."
            )
        else:
            alternative = (
                "Consult the recipient's transplant pharmacist. openFDA flagged a "
                "possible interaction with one or more immunosuppressants; consider "
                "an alternative agent if clinically equivalent."
            )
    else:
        severity = "low"
        alternative = err or "No interactions reported in openFDA against the recipient's current medications or common immunosuppressants."

    payload = {
        "recipient_patient_id": rid,
        "candidate_drug": drug,
        "current_medications": current_medications,
        "flagged_medications": flagged_meds,
        "interactions": interactions,
        "severity": severity,
        "source": source,
        "alternative_suggestion": alternative,
    }
    if patient is not None:
        try:
            DrugInteractionCheck.objects.create(
                recipient_patient_id=patient.id,
                candidate_drug=drug,
                interactions=interactions,
                severity=severity,
                alternative_suggestion=alternative,
            )
        except Exception:
            pass
    return Response(payload)
