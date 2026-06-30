"""Telangana pilot seed data — departments, schemes, SLA policies.

Real Telangana government schemes sourced from:
  * ts.meeseva.gov.in (MeeSeva portal)
  * telanganaseva.gov.in (TS Seva portal)
  * Official Telangana budget documents FY 2023-24 / 2024-25

Pilot districts: Hyderabad, Warangal Urban, Nalgonda.
Primary language: Telugu (te); Urdu (ur) for Hyderabad urban.

Run:
    python -m db.seed.load_seed --state telangana
"""

from __future__ import annotations

from typing import Any

# ---------------------------------------------------------------------------
# Telangana government departments (state='Telangana')
# department_id prefix: TS_ to avoid collision with Odisha IDs
# ---------------------------------------------------------------------------

TS_DEPARTMENTS: list[dict[str, Any]] = [
    {
        "department_id": "TS_WCD",
        "name_en": "Women, Children, Disabled & Senior Citizens (Telangana)",
        "name_or": None,
        "helpline": "181",
        "eabhijoga_dept_code": "TS_WCD",
        "state": "Telangana",
    },
    {
        "department_id": "TS_AGRI",
        "name_en": "Agriculture & Cooperation (Telangana)",
        "name_or": None,
        "helpline": "1800-425-2849",
        "eabhijoga_dept_code": "TS_AGRI",
        "state": "Telangana",
    },
    {
        "department_id": "TS_HEALTH",
        "name_en": "Health, Medical & Family Welfare (Telangana)",
        "name_or": None,
        "helpline": "104",
        "eabhijoga_dept_code": "TS_HFW",
        "state": "Telangana",
    },
    {
        "department_id": "TS_SME",
        "name_en": "School Education (Telangana)",
        "name_or": None,
        "helpline": "1800-425-8884",
        "eabhijoga_dept_code": "TS_SME",
        "state": "Telangana",
    },
    {
        "department_id": "TS_SW",
        "name_en": "Social Welfare (Telangana)",
        "name_or": None,
        "helpline": "1800-425-8100",
        "eabhijoga_dept_code": "TS_SW",
        "state": "Telangana",
    },
    {
        "department_id": "TS_BCSC",
        "name_en": "BC, SC, ST & Minorities Welfare (Telangana)",
        "name_or": None,
        "helpline": "1800-425-8284",
        "eabhijoga_dept_code": "TS_BCSC",
        "state": "Telangana",
    },
    {
        "department_id": "TS_REV",
        "name_en": "Revenue, Stamps & Registration (Telangana)",
        "name_or": None,
        "helpline": "1800-425-0025",
        "eabhijoga_dept_code": "TS_REV",
        "state": "Telangana",
    },
]

# ---------------------------------------------------------------------------
# Telangana schemes (10 flagship programs)
# ---------------------------------------------------------------------------

TS_PROGRAMS: list[dict[str, Any]] = [
    {
        "code": "RYTHU_BANDHU",
        "name_en": "Rythu Bandhu — Farmers' Investment Support",
        "name_or": "రైతు బంధు పెట్టుబడి నిధి",
        "department_id": "TS_AGRI",
        "benefit_type": "cash",
        "benefit_amount": 10000,       # Rs. 10,000 per acre per season
        "benefit_frequency": "annual", # 2 seasons = 20,000/year effectively
        "target_population": "Landholding farmers in Telangana (up to 10 acres)",
        "description_en": (
            "Farmers receive Rs. 10,000 per acre per season (two seasons per year) "
            "as investment support for seeds, fertilisers and pesticides. Applies to "
            "own-land farmers registered in Dharani land records. Tenant farmers and "
            "those above 10 acres are excluded."
        ),
        "launch_date": "2018-05-10",
        "portal_url": "https://rythubandhu.telangana.gov.in",
        "state": "Telangana",
    },
    {
        "code": "RYTHU_BIMA",
        "name_en": "Rythu Bima — Farmer Life Insurance",
        "name_or": "రైతు బీమా జీవిత బీమా",
        "department_id": "TS_AGRI",
        "benefit_type": "insurance",
        "benefit_amount": 500000,      # Rs. 5 lakh sum assured
        "benefit_frequency": "one-time",
        "target_population": "All landholding farmers in Telangana (age 18-59)",
        "description_en": (
            "Free group term life insurance of Rs. 5 lakh for landholding farmers "
            "aged 18-59. Premium fully paid by the Telangana government. Covers "
            "natural and accidental death. Nomination is mandatory."
        ),
        "launch_date": "2018-08-14",
        "portal_url": "https://rythubandhu.telangana.gov.in",
        "state": "Telangana",
    },
    {
        "code": "TS_AAROGYASRI",
        "name_en": "TS Aarogyasri Health Care Trust",
        "name_or": "ఆరోగ్యశ్రీ ఆరోగ్య సంరక్షణ",
        "department_id": "TS_HEALTH",
        "benefit_type": "service",
        "benefit_amount": 1000000,     # Rs. 10 lakh per family per year
        "benefit_frequency": "annual",
        "target_population": "BPL / White Ration Card holders in Telangana",
        "description_en": (
            "Cashless secondary and tertiary healthcare up to Rs. 10 lakh per family "
            "per year at empanelled hospitals. Covers 2,966 procedures. Beneficiaries "
            "identified through White Ration Cards (BPL). No premium charged."
        ),
        "launch_date": "2007-04-02",
        "portal_url": "https://aarogyasri.telangana.gov.in",
        "state": "Telangana",
    },
    {
        "code": "KCR_KIT",
        "name_en": "KCR Kit — Maternal & New-born Benefit",
        "name_or": "కేసీఆర్ కిట్ మాతృత్వ ప్రయోజనాలు",
        "department_id": "TS_WCD",
        "benefit_type": "in-kind",
        "benefit_amount": 13000,       # approx cash component
        "benefit_frequency": "one-time",
        "target_population": "All pregnant women delivering in government hospitals in Telangana",
        "description_en": (
            "Two kits provided: Kit 1 at 7 months of pregnancy (maternity wear, "
            "nutrition supplements, health tools); Kit 2 post-delivery (baby clothing, "
            "accessories). Cash incentive Rs. 13,000 deposited directly. Available "
            "only for institutional deliveries at govt hospitals."
        ),
        "launch_date": "2017-06-02",
        "portal_url": "https://wdcw.telangana.gov.in",
        "state": "Telangana",
    },
    {
        "code": "KALYANA_LAKSHMI",
        "name_en": "Kalyana Lakshmi / Shaadi Mubarak — Marriage Assistance",
        "name_or": "కళ్యాణలక్ష్మి షాదీ ముబారక్ వివాహ సహాయం",
        "department_id": "TS_BCSC",
        "benefit_type": "cash",
        "benefit_amount": 100116,      # Rs. 1,00,116
        "benefit_frequency": "one-time",
        "target_population": "SC/ST/BC/Minority girls getting married for first time in Telangana",
        "description_en": (
            "Rs. 1,00,116 deposited to the bride's bank account (Aadhaar-linked) on "
            "the occasion of her first marriage. Eligibility: SC/ST/BC/Minority "
            "communities, family income below Rs. 2L p.a., bride aged 18+ at marriage. "
            "'Kalyana Lakshmi' for SC/ST/BC; 'Shaadi Mubarak' for minorities."
        ),
        "launch_date": "2014-10-02",
        "portal_url": "https://telanganaepass.cgg.gov.in",
        "state": "Telangana",
    },
    {
        "code": "DALIT_BANDHU",
        "name_en": "Dalit Bandhu — SC Family Economic Upliftment",
        "name_or": "దళిత్ బందు ఎస్సీ కుటుంబ ఆర్థిక అభివృద్ధి",
        "department_id": "TS_BCSC",
        "benefit_type": "cash",
        "benefit_amount": 1000000,     # Rs. 10 lakh one-time
        "benefit_frequency": "one-time",
        "target_population": "SC families in Telangana (one beneficiary per household)",
        "description_en": (
            "Rs. 10 lakh direct transfer to an SC family for self-employment / "
            "enterprise. One beneficiary per household. Selection via gram sabha. "
            "No repayment — it is a grant, not a loan. Beneficiary may choose any "
            "viable economic activity."
        ),
        "launch_date": "2021-08-16",
        "portal_url": "https://dalitbandhu.telangana.gov.in",
        "state": "Telangana",
    },
    {
        "code": "TS_AASARA",
        "name_en": "Aasara Pensions — Social Security",
        "name_or": "ఆసరా పెన్షన్లు సామాజిక భద్రత",
        "department_id": "TS_SW",
        "benefit_type": "cash",
        "benefit_amount": 2016,        # base pension; disability = 3016
        "benefit_frequency": "monthly",
        "target_population": (
            "Old age (60+), widows, weavers, toddy tappers, single women, "
            "HIV+ persons, disability, inter-caste marriage beneficiaries "
            "in Telangana"
        ),
        "description_en": (
            "Monthly pension of Rs. 2,016 for old-age (60+), widows, single women, "
            "weavers and toddy tappers. Disability pension is Rs. 3,016. Deposited "
            "directly to bank account on the 1st of each month. Income limit: "
            "agricultural land below 2.5 acres (irrigated) or 5 acres (dry)."
        ),
        "launch_date": "2014-06-02",
        "portal_url": "https://pensionportal.telangana.gov.in",
        "state": "Telangana",
    },
    {
        "code": "VIDYA_KANUKA",
        "name_en": "Vidya Kanuka — Free School Kit",
        "name_or": "విద్య కానుక ఉచిత పాఠశాల కిట్",
        "department_id": "TS_SME",
        "benefit_type": "in-kind",
        "benefit_amount": None,
        "benefit_frequency": "annual",
        "target_population": "All students in Classes 1-10 in Telangana government schools",
        "description_en": (
            "Annual school kit for every child enrolled in a Telangana government "
            "school (Classes 1-10). Kit includes: school bag, notebooks, geometry "
            "box, crayons, pencils, eraser, sharpener, scale, uniform (2 sets), "
            "socks and shoes. Distributed at the start of each academic year."
        ),
        "launch_date": "2019-07-01",
        "portal_url": "https://schooledu.telangana.gov.in",
        "state": "Telangana",
    },
    {
        "code": "GRUHA_JYOTHI",
        "name_en": "Gruha Jyothi — Free Electricity (200 Units)",
        "name_or": "గృహ జ్యోతి ఉచిత విద్యుత్",
        "department_id": "TS_REV",
        "benefit_type": "subsidy",
        "benefit_amount": None,
        "benefit_frequency": "monthly",
        "target_population": "Domestic electricity consumers using up to 200 units/month in Telangana",
        "description_en": (
            "Zero electricity bill for domestic consumers consuming up to 200 units "
            "per month. Full subsidy credited directly against the bill by TSSPDCL / "
            "TSNPDCL. A separate connection per household is required; commercial "
            "connections are excluded."
        ),
        "launch_date": "2023-07-01",
        "portal_url": "https://tssouthernpower.com",
        "state": "Telangana",
    },
    {
        "code": "TS_2BHK",
        "name_en": "2BHK Housing Scheme — Free Houses for Poor",
        "name_or": "2బీహెచ్‌కే గృహ పథకం పేదలకు ఉచిత ఇళ్ళు",
        "department_id": "TS_SW",
        "benefit_type": "in-kind",
        "benefit_amount": None,
        "benefit_frequency": "one-time",
        "target_population": "Landless BPL families without a pucca house in Telangana",
        "description_en": (
            "Free two-bedroom house (560 sq ft) to landless BPL families. House "
            "includes basic amenities: water connection, electricity, LPG connection. "
            "Title in the woman's name. Priority to SC/ST, widows, disabled persons. "
            "Beneficiaries identified via Socio-Economic Caste Census (SECC) data."
        ),
        "launch_date": "2018-08-15",
        "portal_url": "https://2bhk.telangana.gov.in",
        "state": "Telangana",
    },
]

# ---------------------------------------------------------------------------
# Eligibility rules for key TS schemes (json-logic-qubit DSL)
# ---------------------------------------------------------------------------

TS_RYTHU_BANDHU_RULES: list[dict[str, Any]] = [
    {
        "rule_name": "telangana_resident",
        "rule_expression": '{"==":[{"var":"state"},"Telangana"]}',
        "priority": 1,
    },
    {
        "rule_name": "has_land",
        "rule_expression": '{">":[{"var":"land_acres"},0]}',
        "priority": 2,
    },
    {
        "rule_name": "land_cap_10_acres",
        "rule_expression": '{"<=":[{"var":"land_acres"},10]}',
        "priority": 3,
    },
]

TS_KALYANA_LAKSHMI_RULES: list[dict[str, Any]] = [
    {
        "rule_name": "telangana_resident",
        "rule_expression": '{"==":[{"var":"state"},"Telangana"]}',
        "priority": 1,
    },
    {
        "rule_name": "gender_female",
        "rule_expression": '{"==":[{"var":"gender"},"F"]}',
        "priority": 2,
    },
    {
        "rule_name": "age_18_plus",
        "rule_expression": '{">=":[{"var":"age"},18]}',
        "priority": 3,
    },
    {
        "rule_name": "income_cap",
        "rule_expression": '{"<":[{"var":"household_income"},200000]}',
        "priority": 4,
    },
    {
        "rule_name": "caste_eligible",
        "rule_expression": '{"in":[{"var":"caste_category"},["SC","ST","OBC"]]}',
        "priority": 5,
    },
]

TS_DALIT_BANDHU_RULES: list[dict[str, Any]] = [
    {
        "rule_name": "telangana_resident",
        "rule_expression": '{"==":[{"var":"state"},"Telangana"]}',
        "priority": 1,
    },
    {
        "rule_name": "caste_sc",
        "rule_expression": '{"==":[{"var":"caste_category"},"SC"]}',
        "priority": 2,
    },
]

TS_AASARA_RULES: list[dict[str, Any]] = [
    {
        "rule_name": "telangana_resident",
        "rule_expression": '{"==":[{"var":"state"},"Telangana"]}',
        "priority": 1,
    },
    {
        "rule_name": "age_or_widow",
        "rule_expression": '{"or":[{">=":[{"var":"age"},60]},{"==":[{"var":"marital_status"},"widow"]}]}',
        "priority": 2,
    },
]

TS_AAROGYASRI_RULES: list[dict[str, Any]] = [
    {
        "rule_name": "telangana_resident",
        "rule_expression": '{"==":[{"var":"state"},"Telangana"]}',
        "priority": 1,
    },
    {
        "rule_name": "bpl_status",
        "rule_expression": '{"==":[{"var":"bpl_status"},true]}',
        "priority": 2,
    },
]

# Map program code → its rules list
TS_ELIGIBILITY_RULES: dict[str, list[dict[str, Any]]] = {
    "RYTHU_BANDHU": TS_RYTHU_BANDHU_RULES,
    "KALYANA_LAKSHMI": TS_KALYANA_LAKSHMI_RULES,
    "DALIT_BANDHU": TS_DALIT_BANDHU_RULES,
    "TS_AASARA": TS_AASARA_RULES,
    "TS_AAROGYASRI": TS_AAROGYASRI_RULES,
}

# ---------------------------------------------------------------------------
# SLA policies for Telangana (reuses existing grievance_categories)
# ---------------------------------------------------------------------------

TS_SLA_POLICIES: list[dict[str, Any]] = [
    {
        "department_id": "TS_AGRI",
        "category_id": "PAYMENT_FAILURE",
        "first_response_hours": 24,
        "resolution_hours": 336,
        "escalation_level_1_h": 168,
        "escalation_level_2_h": 240,
    },
    {
        "department_id": "TS_HEALTH",
        "category_id": "STATUS_INQUIRY",
        "first_response_hours": 6,
        "resolution_hours": 72,
        "escalation_level_1_h": 24,
        "escalation_level_2_h": 48,
    },
    {
        "department_id": "TS_WCD",
        "category_id": "PAYMENT_FAILURE",
        "first_response_hours": 24,
        "resolution_hours": 336,
        "escalation_level_1_h": 168,
        "escalation_level_2_h": 240,
    },
    {
        "department_id": "TS_BCSC",
        "category_id": "ELIGIBILITY_REJECT",
        "first_response_hours": 24,
        "resolution_hours": 240,
        "escalation_level_1_h": 96,
        "escalation_level_2_h": 168,
    },
    {
        "department_id": "TS_SW",
        "category_id": "PAYMENT_FAILURE",
        "first_response_hours": 12,
        "resolution_hours": 168,
        "escalation_level_1_h": 48,
        "escalation_level_2_h": 96,
    },
    {
        "department_id": "TS_SME",
        "category_id": "STATUS_INQUIRY",
        "first_response_hours": 24,
        "resolution_hours": 96,
        "escalation_level_1_h": 48,
        "escalation_level_2_h": 72,
    },
    {
        "department_id": "TS_REV",
        "category_id": "STATUS_INQUIRY",
        "first_response_hours": 24,
        "resolution_hours": 120,
        "escalation_level_1_h": 48,
        "escalation_level_2_h": 96,
    },
]
