"""Sample master categories + sub-services for salon desks."""

from __future__ import annotations

# (name, duration_minutes, price)
SAMPLE_CATALOGUE: list[dict] = [
    {
        "name": "Haircuts & Styling",
        "icon": "scissors",
        "sort_order": 10,
        "services": [
            ("Men's Haircut", 30, 200),
            ("Women's Haircut", 45, 400),
            ("Kids Haircut", 25, 150),
            ("Hair Trim", 20, 250),
            ("Layer Cut", 45, 500),
            ("Feather Cut", 45, 500),
            ("Bob Cut", 45, 450),
            ("Hair Styling", 30, 300),
        ],
    },
    {
        "name": "Hair Wash & Conditioning",
        "icon": "droplets",
        "sort_order": 20,
        "services": [
            ("Normal Hair Wash", 15, 150),
            ("Shampoo & Conditioning", 25, 250),
            ("Deep Conditioning", 40, 500),
            ("Hair Spa Wash", 45, 700),
            ("Anti-Dandruff Wash", 30, 350),
        ],
    },
    {
        "name": "Hair Spa & Treatments",
        "icon": "sparkles",
        "sort_order": 30,
        "services": [
            ("Basic Hair Spa", 60, 700),
            ("Advanced Hair Spa", 75, 1200),
            ("Keratin Treatment", 120, 2500),
            ("Smoothening", 120, 3000),
            ("Hair Botox", 120, 3500),
            ("Scalp Treatment", 45, 1000),
        ],
    },
    {
        "name": "Hair Coloring",
        "icon": "palette",
        "sort_order": 40,
        "services": [
            ("Global Hair Color", 90, 1500),
            ("Root Touch-Up", 45, 600),
            ("Highlights", 90, 1800),
            ("Balayage", 120, 3000),
            ("Fashion Hair Color", 90, 2000),
            ("Beard Coloring", 20, 300),
        ],
    },
    {
        "name": "Hair Straightening & Perming",
        "icon": "wind",
        "sort_order": 50,
        "services": [
            ("Hair Straightening", 120, 2500),
            ("Hair Rebonding", 150, 3000),
            ("Permanent Curls", 120, 2500),
            ("Hair Smoothening", 120, 3000),
        ],
    },
    {
        "name": "Beard & Moustache",
        "icon": "user",
        "sort_order": 60,
        "services": [
            ("Beard Trim", 15, 100),
            ("Beard Styling", 20, 200),
            ("Clean Shave", 15, 100),
            ("Moustache Trim", 10, 50),
            ("Beard Spa", 30, 350),
        ],
    },
    {
        "name": "Facial & Skin Care",
        "icon": "smile",
        "sort_order": 70,
        "services": [
            ("Basic Facial", 45, 600),
            ("Gold Facial", 60, 900),
            ("Diamond Facial", 75, 1200),
            ("Cleanup", 30, 400),
            ("Fruit Facial", 45, 700),
            ("Anti-Acne Facial", 60, 1000),
        ],
    },
    {
        "name": "Manicure & Pedicure",
        "icon": "hand",
        "sort_order": 80,
        "services": [
            ("Basic Manicure", 30, 300),
            ("Spa Manicure", 45, 600),
            ("Basic Pedicure", 40, 400),
            ("Spa Pedicure", 55, 800),
            ("Nail Polish", 15, 100),
        ],
    },
    {
        "name": "Threading & Waxing",
        "icon": "thread",
        "sort_order": 90,
        "services": [
            ("Eyebrow Threading", 10, 50),
            ("Upper Lip", 5, 30),
            ("Full Face Threading", 20, 150),
            ("Full Arms Waxing", 30, 350),
            ("Half Legs Waxing", 25, 250),
            ("Full Legs Waxing", 40, 450),
            ("Full Body Waxing", 90, 1500),
        ],
    },
    {
        "name": "Makeup & Party Makeup",
        "icon": "lipstick",
        "sort_order": 100,
        "services": [
            ("Basic Makeup", 45, 1000),
            ("Party Makeup", 60, 2000),
            ("Engagement Makeup", 90, 5000),
            ("Bridal Makeup", 150, 10000),
            ("Hairstyling for Events", 45, 800),
        ],
    },
    {
        "name": "Hair Extensions",
        "icon": "layers",
        "sort_order": 110,
        "services": [
            ("Clip-in Extensions", 30, 1000),
            ("Hair Extension Installation", 90, 2500),
            ("Extension Removal", 30, 800),
        ],
    },
    {
        "name": "Special Packages",
        "icon": "gift",
        "sort_order": 120,
        "services": [
            ("Haircut + Hair Wash", 45, 350),
            ("Haircut + Beard Trim", 40, 350),
            ("Facial + Cleanup", 60, 900),
            ("Hair Spa + Haircut", 75, 1000),
            ("Complete Grooming Package", 90, 1500),
        ],
    },
]
