"""Synthetic reference data (fixed seed). Every person, figure and clinical
reference value here is fictional and for training only - never clinical use."""
from __future__ import annotations

import random
from datetime import date, timedelta

SEED = 20261217

DEPARTMENTS = {
    "general_medicine": "General Medicine",
    "dermatology": "Dermatology",
    "cardiology": "Cardiology",
    "orthopaedics": "Orthopaedics",
    "paediatrics": "Paediatrics",
    "ent": "ENT",
    "neurology": "Neurology",
    "gastroenterology": "Gastroenterology",
    "emergency": "Emergency",
}

CONSULTATION_FEES = {d: fee for d, fee in zip(DEPARTMENTS, [500, 700, 900, 800, 600, 600, 900, 800, 1200])}

DOCTORS = [
    ("D-01", "Dr. Arjun Kapoor", "general_medicine"),
    ("D-02", "Dr. Leela Menon", "dermatology"),
    ("D-03", "Dr. Vikram Iyer", "cardiology"),
    ("D-04", "Dr. Nandini Bose", "dermatology"),
    ("D-05", "Dr. Farhan Qureshi", "orthopaedics"),
    ("D-06", "Dr. Priya Nair", "paediatrics"),
    ("D-07", "Dr. Sameer Joshi", "ent"),
    ("D-08", "Dr. Kavya Reddy", "neurology"),
    ("D-09", "Dr. Rohan Das", "gastroenterology"),
    ("D-10", "Dr. Meghna Sethi", "emergency"),
]

# Weekly schedule: weekdays Monday(0)..Saturday(5); morning and afternoon sessions.
SESSIONS = [("09:00", "13:00"), ("14:00", "17:00")]
SLOT_MINUTES = 30

_FIRST = ["Asha", "Ravi", "Neha", "Karan", "Divya", "Imran", "Sneha", "Rahul", "Pooja", "Aditya", "Fatima", "Joseph"]
_LAST = ["Verma", "Kumar", "Sharma", "Singh", "Patel", "Khan", "Gupta", "Mehta", "Rao", "Thomas", "Mishra", "Pillai"]


def patients(count: int = 10) -> list[dict]:
    rng = random.Random(SEED)
    out = [
        {"patient_id": "P-1001", "full_name": "Asha Verma", "dob": "1988-04-12", "gender": "female",
         "phone": "+91 90000 11001", "email": "asha.verma@example.test", "insurance_id": "INS-778201",
         "allergies": ["penicillin"]},
        {"patient_id": "P-1002", "full_name": "Ravi Kumar", "dob": "1975-09-30", "gender": "male",
         "phone": "+91 90000 11002", "email": "ravi.kumar@example.test", "insurance_id": "INS-778202",
         "allergies": []},
    ]
    for i in range(3, count + 1):
        first, last = rng.choice(_FIRST), rng.choice(_LAST)
        dob = date(1950, 1, 1) + timedelta(days=rng.randint(0, 25000))
        out.append({
            "patient_id": f"P-{1000 + i}", "full_name": f"{first} {last}", "dob": dob.isoformat(),
            "gender": rng.choice(["female", "male"]), "phone": f"+91 90000 {11000 + i}",
            "email": f"{first.lower()}.{last.lower()}{i}@example.test", "insurance_id": f"INS-7782{i:02d}",
            "allergies": rng.choice([[], [], ["sulfa"], ["nsaid"]]),
        })
    return out


# code: name, category, unit_price, stock, reorder_level, allergy_class, max_daily_mg, unit_mg
DRUGS = {
    "AMOX500": ("Amoxicillin 500 mg", "antibiotic", 12.0, 400, 100, "penicillin", 3000, 500),
    "AZI500": ("Azithromycin 500 mg", "antibiotic", 25.0, 200, 50, None, 500, 500),
    "CLAR500": ("Clarithromycin 500 mg", "antibiotic", 30.0, 150, 40, None, 1000, 500),
    "PARA500": ("Paracetamol 500 mg", "analgesic", 2.0, 2000, 300, None, 4000, 500),
    "IBU400": ("Ibuprofen 400 mg", "analgesic", 3.5, 800, 150, "nsaid", 2400, 400),
    "ASP75": ("Aspirin 75 mg", "antiplatelet", 1.5, 600, 100, "nsaid", 325, 75),
    "WARF5": ("Warfarin 5 mg", "anticoagulant", 6.0, 120, 30, None, 10, 5),
    "METF500": ("Metformin 500 mg", "antidiabetic", 2.5, 900, 200, None, 2550, 500),
    "ATOR20": ("Atorvastatin 20 mg", "statin", 9.0, 500, 100, None, 80, 20),
    "SIMV40": ("Simvastatin 40 mg", "statin", 7.0, 60, 50, None, 40, 40),
    "AMLO5": ("Amlodipine 5 mg", "antihypertensive", 4.0, 700, 120, None, 10, 5),
    "CETI10": ("Cetirizine 10 mg", "antihistamine", 2.0, 500, 80, None, 10, 10),
    "OMEP20": ("Omeprazole 20 mg", "gastro", 4.5, 650, 100, None, 40, 20),
    "COTRI": ("Co-trimoxazole 960 mg", "antibiotic", 8.0, 90, 30, "sulfa", 1920, 960),
}

# (drug_a, drug_b): severity, message, knowledge-base source id
INTERACTIONS = {
    ("WARF5", "ASP75"): ("major", "Increased bleeding risk when an anticoagulant is combined with an antiplatelet.",
                         "KB-DRUG-001"),
    ("WARF5", "IBU400"): ("major", "NSAIDs with anticoagulants increase bleeding risk.", "KB-DRUG-002"),
    ("SIMV40", "CLAR500"): ("major", "Clarithromycin raises simvastatin levels (myopathy risk).", "KB-DRUG-003"),
    ("ATOR20", "CLAR500"): ("moderate", "Clarithromycin may raise atorvastatin levels.", "KB-DRUG-004"),
    ("IBU400", "ASP75"): ("moderate", "Ibuprofen may reduce the antiplatelet effect of low-dose aspirin.",
                          "KB-DRUG-005"),
    ("WARF5", "CLAR500"): ("moderate", "Macrolide antibiotics may increase anticoagulant effect.", "KB-DRUG-006"),
}

ALLERGY_SOURCE = "KB-DRUG-010"
DOSE_SOURCE = "KB-DRUG-020"

# code: name, unit, low, high, critical_low, critical_high, test_group, price
LAB_TESTS = {
    "HB": ("Haemoglobin", "g/dL", 12.0, 16.0, 7.0, 20.0, "haematology", 150),
    "WBC": ("White cell count", "10^9/L", 4.0, 11.0, 2.0, 30.0, "haematology", 150),
    "PLT": ("Platelets", "10^9/L", 150, 400, 50, 1000, "haematology", 150),
    "GLU": ("Fasting glucose", "mg/dL", 70, 100, 50, 400, "biochemistry", 120),
    "K": ("Potassium", "mmol/L", 3.5, 5.1, 2.8, 6.2, "biochemistry", 200),
    "NA": ("Sodium", "mmol/L", 135, 145, 120, 160, "biochemistry", 200),
    "CREAT": ("Creatinine", "mg/dL", 0.6, 1.2, None, 5.0, "biochemistry", 250),
    "TROP": ("Troponin I", "ng/mL", 0.0, 0.04, None, 0.4, "cardiac", 900),
    "HBA1C": ("HbA1c", "%", 4.0, 5.6, None, 14.0, "biochemistry", 450),
}

WARDS = {
    "GEN-A": ("General Ward A", 10, 1500),
    "ICU": ("Intensive Care Unit", 4, 8000),
    "PAED": ("Paediatric Ward", 6, 2000),
}
