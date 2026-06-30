"""Curated Telugu and Urdu name lists for Telangana synthetic citizen generation.

All names are common in public Telugu / Urdu discourse and drawn from
publicly available census name-frequency data. No real individuals are
represented — these are statistical samples for testing only.

Names are split into:
  * TELUGU_MALE_FIRST / TELUGU_FEMALE_FIRST — given names
  * TELUGU_SURNAMES — family names common across castes in TS
  * MUSLIM_MALE_FIRST / MUSLIM_FEMALE_FIRST — names common in Hyderabad
  * MUSLIM_SURNAMES — surnames for Muslim citizens

Caste-skewed surnames are listed at the end of TELUGU_SURNAMES so the
generator can slice them as needed.
"""

from __future__ import annotations

from typing import Final

# ---------------------------------------------------------------------------
# Telugu names
# ---------------------------------------------------------------------------

TELUGU_MALE_FIRST: Final[list[str]] = [
    "Ravi", "Krishna", "Venkat", "Suresh", "Ramesh", "Mahesh", "Rajesh",
    "Anil", "Arun", "Srinivas", "Prasad", "Naresh", "Ganesh", "Vijay",
    "Mohan", "Kiran", "Srikanth", "Pavan", "Deepak", "Harish", "Rakesh",
    "Nikhil", "Vamsi", "Sai", "Charan", "Naga", "Varun", "Dinesh",
    "Lokesh", "Praveen", "Ranjith", "Sandeep", "Teja", "Rahul", "Sudheer",
    "Bharath", "Chandra", "Bhaskar", "Hemanth", "Naveen", "Arjun",
    "Satish", "Nagesh", "Rajendra", "Balaji", "Sravan", "Karthik",
    "Pradeep", "Shiva", "Madhu", "Ramu", "Venkateswara", "Appa Rao",
    "Govinda", "Siva Prasad", "Ramana", "Subba Rao", "Kondaiah",
]

TELUGU_FEMALE_FIRST: Final[list[str]] = [
    "Priya", "Lakshmi", "Padma", "Radha", "Kavya", "Swathi", "Anusha",
    "Ramya", "Divya", "Sirisha", "Mounika", "Sravanthi", "Deepthi",
    "Madhuri", "Sunitha", "Meghana", "Pooja", "Aparna", "Keerthi",
    "Saritha", "Lalitha", "Vani", "Revathi", "Anitha", "Usha", "Jyothi",
    "Mythili", "Renuka", "Bhavani", "Aruna", "Sarada", "Kamala",
    "Vasantha", "Sudha", "Ratna", "Manjula", "Indira", "Vijaya",
    "Rani", "Tulasi", "Savitri", "Sarojini", "Nirmala", "Santha",
    "Hyma", "Sujatha", "Suma", "Radhika", "Subhadra", "Srilakshmi",
    "Nandini", "Sowmya", "Hema", "Geetha", "Roopa", "Sharada",
]

TELUGU_SURNAMES: Final[list[str]] = [
    # Common across castes
    "Reddy", "Naidu", "Sharma", "Rao", "Kumar", "Chowdary", "Goud",
    "Yadav", "Verma", "Prasad", "Varma", "Murthy", "Babu", "Raju",
    "Nair", "Pillai", "Chetty", "Patil", "Singh", "Gaddam",
    # BC communities
    "Erra", "Kothuri", "Thota", "Vempati", "Basavaraj", "Kattula",
    "Bojja", "Pothula", "Maddela", "Bandam", "Nagam",
    # SC / Dalit surnames
    "Madiga", "Mala", "Chakali", "Mangali", "Dhobi",
    "Boya", "Kurra", "Yerram",
    # ST communities
    "Koya", "Gond", "Lambadi", "Yerukala",
    # OC / Forward communities
    "Brahmin", "Kapu", "Kamma", "Velama", "Raju Caste",
]

# ---------------------------------------------------------------------------
# Muslim / Urdu names (common in Hyderabad)
# ---------------------------------------------------------------------------

MUSLIM_MALE_FIRST: Final[list[str]] = [
    "Mohammed", "Abdul", "Ibrahim", "Syed", "Mir", "Asif", "Khaleel",
    "Akbar", "Zaheer", "Faisal", "Saleem", "Irfan", "Imran", "Shoaib",
    "Waseem", "Tariq", "Arif", "Rafiq", "Iqbal", "Javed",
    "Aziz", "Hameed", "Rashid", "Farooq", "Zubair", "Mukhtar",
]

MUSLIM_FEMALE_FIRST: Final[list[str]] = [
    "Fatima", "Ayesha", "Zainab", "Hina", "Nida", "Sana", "Rehana",
    "Shabana", "Rukhsana", "Nazneen", "Saba", "Nasreen", "Raheela",
    "Asma", "Zubaida", "Nusrat", "Tahira", "Shirin",
]

MUSLIM_SURNAMES: Final[list[str]] = [
    "Khan", "Shaikh", "Pasha", "Ali", "Hussain", "Ahmed", "Siddiqui",
    "Baig", "Qureshi", "Ansari", "Mirza", "Moinuddin", "Osman",
    "Nizamuddin", "Raza", "Razvi",
]

# ---------------------------------------------------------------------------
# Village / locality name pools by district (used for village / block fields)
# ---------------------------------------------------------------------------

TS_LOCALITIES: Final[dict[str, list[str]]] = {
    "Hyderabad": [
        "Mehdipatnam", "Tolichowki", "Banjara Hills", "Jubilee Hills",
        "Ameerpet", "SR Nagar", "Moosapet", "Miyapur", "Dilsukhnagar",
        "Malakpet", "Falaknuma", "Musheerabad", "Begumbazar",
        "Shahalibanda", "Yakutpura",
    ],
    "Warangal Urban": [
        "Hanamkonda", "Kazipet", "Wardhannapet", "Mamnoor", "Elkathurthi",
        "Narsampet", "Parkal", "Dharmasagar", "Rayaparthi", "Sangem",
        "Gudur", "Atmakur", "Shayampet", "Khanapur", "Ghanpur Station",
    ],
    "Nalgonda": [
        "Miryalaguda", "Bhongir", "Suryapet", "Huzurnagar", "Kodad",
        "Devarakonda", "Mothkur", "Nakrekal", "Chandur", "Thungathurthi",
        "Ramannapeta", "Aler", "Choutuppal", "Pedda Adiserlapalle",
        "Narketpalle",
    ],
}

__all__ = [
    "MUSLIM_FEMALE_FIRST",
    "MUSLIM_MALE_FIRST",
    "MUSLIM_SURNAMES",
    "TELUGU_FEMALE_FIRST",
    "TELUGU_MALE_FIRST",
    "TELUGU_SURNAMES",
    "TS_LOCALITIES",
]
