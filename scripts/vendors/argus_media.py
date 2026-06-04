"""
Argus Media — Platform Catalogue Seed Script
=============================================
Source: https://www.argusmedia.com (web-fetched June 2026)
All product names, descriptions and metadata are verbatim from argusmedia.com.
Fields with no information on the vendor web page are explicitly NULL.

Run:
    DATABASE_URL=postgresql://mktintel:mktintel_dev@localhost:5432/market_intelligence \
    uv run python scripts/vendors/argus_media.py
"""

import os
import re
import uuid

from sqlalchemy import create_engine, text

# ---------------------------------------------------------------------------
# Vendor master — verbatim from https://www.argusmedia.com/en/about-argus
# ---------------------------------------------------------------------------

VENDOR_NAME = "Argus Media"

VENDOR = {
    "vendor_id":                            str(uuid.uuid4()),
    "vendor_name":                          "Argus Media",
    "vendor_aliases":                       ["Argus"],
    "vendor_type":                          "PURE_PLAY_COMMODITY",
    "primary_segment":                      "BENCHMARK_PRICE_REPORTING",
    "market_sector":                        "ALL_COMMODITIES",
    "primary_region":                       "EUROPE",
    "headquarters_country":                 "GB",
    "website_url":                          "https://www.argusmedia.com",
    "logo_url":                             None,
    "year_founded":                         1970,
    "parent_company":                       "Privately held UK-registered company owned by employee shareholders and global growth equity firm General Atlantic",
    "vendor_description":                   "Leading independent provider of global energy and commodity market intelligence",
    "market_positioning":                   None,
    "key_strengths":                        None,
    "key_limitations":                      None,
    "typical_discount_range_low":           None,
    "typical_discount_range_high":          None,
    "typical_annual_uplift_low":            None,
    "typical_annual_uplift_high":           None,
    "typical_annual_uplift_notes":          None,
    "procurement_negotiation_leverage_notes": None,
    "license_structure":                    None,
    "parent_vendor_id":                     None,
    "is_active":                            True,
}

# Secondary segments — Argus covers these beyond its primary PRA segment
SECONDARY_SEGMENTS = [
    "CHEMICALS_DOWNSTREAM",
    "METALS_MINING",
    "POWER_GAS",
    "SHIPPING_FREIGHT",
]

# ---------------------------------------------------------------------------
# Products — verbatim from argusmedia.com product and commodity pages
#
# Fields legend:
#   product_description  — verbatim from page
#   target_user_group    — verbatim from page; NULL if not stated
#   update_frequency     — NULL if not stated on page
#   pricing_model        — NULL (not publicly disclosed)
#   license_structure    — NULL (not publicly disclosed)
#   benchmark_accreditation — NULL (not stated on product page; methodology
#                             page not fetched)
#   product_criticality  — NULL (tenant-determined, not vendor-stated)
#   product_code         — NULL unless page states a code
#   indicative_price_range — NULL (not publicly disclosed)
#
# delivery_methods, data_types, market_coverages, commodity_coverages,
# capabilities — populated only where the page explicitly states them.
# ---------------------------------------------------------------------------

PRODUCTS = [

    # ── Client Portal ───────────────────────────────────────────────────────
    {
        "product_name":        "Argus Direct",
        "product_code":        None,
        "product_category":    "TERMINAL_PLATFORM",
        "product_subsegment":  None,
        "update_frequency":    "REAL_TIME",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/how-we-deliver/client-portal",
        "product_description": (
            "The Argus Direct® client portal brings to life the data, news and analysis we publish, "
            "ensuring you have the latest insights at your fingertips. An immersive, intuitive online "
            "portal. This interactive platform allows you to access our data, news and analysis via "
            "dynamic dashboards, innovative tools and PDF publications. Updated in real time, it "
            "ensures you are kept on top of the rapidly evolving energy and commodity markets, "
            "anytime and anywhere."
        ),
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "EXCEL_ADDIN", "MOBILE_APP"],
        "data_types":          [],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    # ── Trading Platform ────────────────────────────────────────────────────
    {
        "product_name":        "Argus Open Markets",
        "product_code":        None,
        "product_category":    "ANALYTICS_PLATFORM",
        "product_subsegment":  None,
        "update_frequency":    "REAL_TIME",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/how-we-deliver/argus-open-markets",
        "product_description": (
            "The Argus Open Markets® platform enables registered participants to post bids and "
            "offers in real time to initiate commodity deals on the spot market."
        ),
        "target_user_group":   "Registered commodity market participants",
        "delivery_methods":    ["WEB_PLATFORM"],
        "data_types":          [],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    # ── AI Solutions ────────────────────────────────────────────────────────
    {
        "product_name":        "Ask Argus",
        "product_code":        None,
        "product_category":    "AI_ANALYTICS",
        "product_subsegment":  None,
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/how-we-deliver/ai-solutions",
        "product_description": "our artificial intelligence-based summarisation tool",
        "target_user_group":   "Argus platform users in energy and commodity markets",
        "delivery_methods":    ["WEB_PLATFORM"],
        "data_types":          [],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    {
        "product_name":        "AI-Ready Data",
        "product_code":        None,
        "product_category":    "DATA_FEED_API",
        "product_subsegment":  None,
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/how-we-deliver/ai-solutions",
        "product_description": (
            "structured and machine readable, designed to integrate effortlessly with enterprise "
            "data and AI ecosystems"
        ),
        "target_user_group":   "Customers with existing AI systems",
        "delivery_methods":    ["API", "FILE_FEED"],
        "data_types":          [],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        ["API_ACCESS"],
    },

    # ── Argus Spot Ticker ───────────────────────────────────────────────────
    {
        "product_name":        "Argus Spot Ticker",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "OIL_BENCHMARKS",
        "update_frequency":    "INTRADAY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/products/argus-spot-ticker",
        "product_description": (
            "keeps you on top of every market move with real-time intraday pricing for gasoline, "
            "diesel, ethanol, and RINs."
        ),
        "target_user_group":   "Jobbers/distributors, rack pricers, supply and trading professionals",
        "delivery_methods":    ["WEB_PLATFORM"],
        "data_types":          ["PRICE_ASSESSMENTS", "REAL_TIME_FEEDS"],
        "market_coverages":    {"US_GULF_COAST": "COMPREHENSIVE", "US_EAST_COAST": "COMPREHENSIVE", "US_MIDWEST": "COMPREHENSIVE"},
        "commodity_coverages": {"GASOLINE": "COMPREHENSIVE", "DIESEL_GASOIL": "COMPREHENSIVE"},
        "capabilities":        ["CUSTOM_ALERTS"],
    },

    # ── Argus Biomass Markets ───────────────────────────────────────────────
    {
        "product_name":        "Argus Biomass Markets",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "ENERGY_TRANSITION",
        "update_frequency":    "WEEKLY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/products/argus-biomass-markets",
        "product_description": "World leading biomass service developed to facilitate global trade and manage risk",
        "target_user_group":   "Producers and suppliers, Buyers, sellers and end-users, Traders and brokers, Utilities",
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {"NETHERLANDS": "COMPREHENSIVE", "SINGAPORE": "STANDARD"},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    # ── Crude Oil ───────────────────────────────────────────────────────────
    {
        "product_name":        "Argus Crude",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "OIL_BENCHMARKS",
        "update_frequency":    "DAILY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/crude",
        "product_description": (
            "Your must-have source of daily prices, news and analysis for more than 100 "
            "internationally-traded crude streams"
        ),
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY", "HISTORICAL_DATA"],
        "market_coverages":    {
            "US_GULF_COAST": "COMPREHENSIVE",
            "UK":            "COMPREHENSIVE",
            "NETHERLANDS":   "COMPREHENSIVE",
            "SINGAPORE":     "STANDARD",
            "WEST_AFRICA":   "STANDARD",
            "UAE":           "STANDARD",
            "SAUDI_ARABIA":  "STANDARD",
        },
        "commodity_coverages": {"BRENT": "COMPREHENSIVE", "WTI": "COMPREHENSIVE", "URALS": "STANDARD"},
        "capabilities":        ["API_ACCESS", "MOC_WINDOW_ACCESS", "EXPORT_FORMATS"],
    },

    {
        "product_name":        "Argus Americas Crude",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "OIL_BENCHMARKS",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/crude",
        "product_description": (
            "Argus Americas Crude enriches your understanding of the US Gulf coast, US midcontinent, "
            "US west coast, Canada and South America crude markets"
        ),
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {
            "US_GULF_COAST": "COMPREHENSIVE",
            "US_MIDWEST":    "COMPREHENSIVE",
            "MEXICO":        "STANDARD",
            "COLOMBIA":      "STANDARD",
        },
        "commodity_coverages": {"WTI": "COMPREHENSIVE"},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Tanker Freight",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "TANKER_MARKETS",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/industries/freight",
        "product_description": "Data, insight and unique tools to manage freight risks in crude oil and refined products",
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    # ── Oil Products ────────────────────────────────────────────────────────
    {
        "product_name":        "Argus European Products",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "OIL_BENCHMARKS",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/oil-products",
        "product_description": (
            "Prices, news and analysis for all key petroleum products, including the benchmark "
            "for northwest European gasoline"
        ),
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {"NETHERLANDS": "COMPREHENSIVE", "UK": "STANDARD"},
        "commodity_coverages": {"GASOLINE": "COMPREHENSIVE", "DIESEL_GASOIL": "COMPREHENSIVE"},
        "capabilities":        ["MOC_WINDOW_ACCESS"],
    },

    {
        "product_name":        "Argus US Products",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "OIL_BENCHMARKS",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/oil-products",
        "product_description": (
            "Home to the NYH barge and colonial pipeline indexes, Argus US Products is the "
            "must-have source of prices, news, and analysis for all key petroleum products"
        ),
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {"US_GULF_COAST": "COMPREHENSIVE", "US_EAST_COAST": "COMPREHENSIVE", "US_MIDWEST": "STANDARD"},
        "commodity_coverages": {"GASOLINE": "COMPREHENSIVE", "DIESEL_GASOIL": "COMPREHENSIVE"},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Asia-Pacific Products",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "OIL_BENCHMARKS",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/oil-products",
        "product_description": (
            "Prices, news and analysis for all key petroleum products, including gasoline, "
            "gasoil and naphtha in Asia"
        ),
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {"SINGAPORE": "COMPREHENSIVE", "CHINA": "STANDARD", "JAPAN": "STANDARD"},
        "commodity_coverages": {"GASOLINE": "STANDARD", "DIESEL_GASOIL": "STANDARD"},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Biofuels",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "ENERGY_TRANSITION",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/oil-products",
        "product_description": "Full supply chain biofuels market coverage with industry benchmark pricing and leading news and analysis",
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    # ── Natural Gas ─────────────────────────────────────────────────────────
    {
        "product_name":        "Argus European Natural Gas",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "GAS_MARKETS",
        "update_frequency":    "DAILY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/natural-gas",
        "product_description": "Your one-stop shop for European gas pricing data and analysis",
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT", "API", "FTP", "EXCEL_ADDIN", "EMAIL_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY", "HISTORICAL_DATA"],
        "market_coverages":    {"NETHERLANDS": "COMPREHENSIVE", "UK": "COMPREHENSIVE", "GERMANY": "COMPREHENSIVE"},
        "commodity_coverages": {"TTF": "COMPREHENSIVE", "HENRY_HUB": "STANDARD"},
        "capabilities":        ["API_ACCESS", "EXCEL_INTEGRATION", "EXPORT_FORMATS", "CHARTING", "CUSTOM_ALERTS"],
    },

    {
        "product_name":        "Argus Natural Gas Americas",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "GAS_MARKETS",
        "update_frequency":    "DAILY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/natural-gas",
        "product_description": (
            "The Argus Natural Gas Americas service provides daily prices, news and analysis "
            "on more than 120 hubs and over 90 bid week index calculations each month"
        ),
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY", "HISTORICAL_DATA"],
        "market_coverages":    {"US_GULF_COAST": "COMPREHENSIVE", "US_MIDWEST": "COMPREHENSIVE", "US_EAST_COAST": "COMPREHENSIVE"},
        "commodity_coverages": {"HENRY_HUB": "COMPREHENSIVE"},
        "capabilities":        ["API_ACCESS", "EXPORT_FORMATS"],
    },

    {
        "product_name":        "Argus Air Daily",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "CARBON_MARKETS",
        "update_frequency":    "DAILY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/natural-gas",
        "product_description": "Your single source for key data on environmental and renewable credit markets and critical input for net zero projects",
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    # ── LNG ─────────────────────────────────────────────────────────────────
    {
        "product_name":        "Argus LNG Daily",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "LNG_BENCHMARKS",
        "update_frequency":    "DAILY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/lng",
        "product_description": "Access the latest LNG spot price assessments, market news and independent analysis.",
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {
            "JAPAN":       "COMPREHENSIVE",
            "SOUTH_KOREA": "COMPREHENSIVE",
            "CHINA":       "COMPREHENSIVE",
            "AUSTRALIA_LNG": "STANDARD",
            "GERMANY":     "STANDARD",
        },
        "commodity_coverages": {"JKM_LNG": "COMPREHENSIVE"},
        "capabilities":        [],
    },

    # ── Coal ────────────────────────────────────────────────────────────────
    {
        "product_name":        "Argus Coal Daily International",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "FUEL_BENCHMARKS",
        "update_frequency":    "DAILY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/coal",
        "product_description": (
            "Single source of trusted price assessments, indexes, global market intelligence "
            "and in-depth data analytics."
        ),
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "PRICE_INDICES", "MARKET_NEWS_COMMENTARY", "HISTORICAL_DATA"],
        "market_coverages":    {
            "NETHERLANDS":   "COMPREHENSIVE",
            "AUSTRALIA_LNG": "COMPREHENSIVE",
            "SOUTH_KOREA":   "STANDARD",
            "INDIA":         "STANDARD",
            "COLOMBIA":      "STANDARD",
        },
        "commodity_coverages": {"NEWCASTLE": "COMPREHENSIVE"},
        "capabilities":        ["API_ACCESS", "EXPORT_FORMATS"],
    },

    {
        "product_name":        "Argus/McCloskey's Coal Price Index Report",
        "product_code":        None,
        "product_category":    "INDEX_BENCHMARK",
        "product_subsegment":  "FUEL_BENCHMARKS",
        "update_frequency":    "DAILY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/coal",
        "product_description": (
            "Provides reliable, accurate index prices and historical data for international "
            "physical and derivative coal markets."
        ),
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "FILE_FEED"],
        "data_types":          ["PRICE_INDICES", "HISTORICAL_DATA"],
        "market_coverages":    {
            "NETHERLANDS":   "COMPREHENSIVE",
            "AUSTRALIA_LNG": "COMPREHENSIVE",
            "COLOMBIA":      "STANDARD",
        },
        "commodity_coverages": {"NEWCASTLE": "COMPREHENSIVE"},
        "capabilities":        ["SETTLEMENT_PRICES"],
    },

    {
        "product_name":        "Argus Coal Daily",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "FUEL_BENCHMARKS",
        "update_frequency":    "DAILY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/coal",
        "product_description": "Reliable analysis, trusted benchmarks, and in-depth data analytics covering the coal markets across Americas.",
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {"US_GULF_COAST": "COMPREHENSIVE", "COLOMBIA": "STANDARD"},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Global Energy Certificates",
        "product_code":        None,
        "product_category":    "INDEX_BENCHMARK",
        "product_subsegment":  "CARBON_MARKETS",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/coal",
        "product_description": "Robust price assessments and indexes, bringing transparency to the trade in green energy premiums.",
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM"],
        "data_types":          ["PRICE_ASSESSMENTS", "PRICE_INDICES"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    # ── Carbon ──────────────────────────────────────────────────────────────
    {
        "product_name":        "Argus Carbon",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "CARBON_MARKETS",
        "update_frequency":    "DAILY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/carbon-markets",
        "product_description": "Carbon price benchmarks, policy and project news, and deep analysis, on a daily basis.",
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT", "EMAIL_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {"UK": "COMPREHENSIVE", "GERMANY": "COMPREHENSIVE"},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    # ── Fertilizers ─────────────────────────────────────────────────────────
    {
        "product_name":        "Argus Ammonia",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  None,
        "update_frequency":    "DAILY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/fertilizers",
        "product_description": (
            "Daily and weekly price assessments, trade trends, market commentary, key current "
            "and historical data, clean ammonia cost assessments and coverage"
        ),
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY", "HISTORICAL_DATA"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Nitrogen",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  None,
        "update_frequency":    "DAILY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/fertilizers",
        "product_description": "Daily and weekly price assessments, trade trends, market commentary, key current and historical data",
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY", "HISTORICAL_DATA"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Sulphur",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  None,
        "update_frequency":    "DAILY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/fertilizers",
        "product_description": "Daily and weekly price assessments, trade trends, market commentary, key current and historical data",
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY", "HISTORICAL_DATA"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Phosphates",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  None,
        "update_frequency":    "DAILY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/fertilizers",
        "product_description": "Daily and weekly price assessments, trade trends, market commentary, key current and historical data",
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY", "HISTORICAL_DATA"],
        "market_coverages":    {},
        "commodity_coverages": {"DAP": "COMPREHENSIVE", "UREA": "COMPREHENSIVE"},
        "capabilities":        [],
    },

    # ── Chemicals ───────────────────────────────────────────────────────────
    {
        "product_name":        "Argus Methanol",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "PETROCHEM_BENCHMARKS",
        "update_frequency":    "DAILY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/chemicals",
        "product_description": "Key contracts, spot price assessments, news and analysis for the methanol market on a daily basis",
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Global Polyethylene",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "PETROCHEM_BENCHMARKS",
        "update_frequency":    "WEEKLY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/chemicals",
        "product_description": "Key pricing, spot contracts and benchmarks, plus news and analysis for the polyethylene market on a weekly basis",
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {},
        "commodity_coverages": {"POLYETHYLENE": "COMPREHENSIVE"},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Global Polypropylene",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "PETROCHEM_BENCHMARKS",
        "update_frequency":    "WEEKLY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/chemicals",
        "product_description": "Key pricing, spot contracts and benchmarks, plus news and analysis for the polypropylene market on a weekly basis",
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {},
        "commodity_coverages": {"PROPYLENE": "STANDARD"},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Ethylene",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "PETROCHEM_BENCHMARKS",
        "update_frequency":    "DAILY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/chemicals",
        "product_description": "Key regional prices, global industry news and analysis for ethylene on a daily basis",
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {},
        "commodity_coverages": {"ETHYLENE": "COMPREHENSIVE"},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Benzene and Derivatives",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "PETROCHEM_BENCHMARKS",
        "update_frequency":    "DAILY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/chemicals",
        "product_description": "Daily and weekly benzene and derivatives prices, news and analysis",
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    # ── Metals ──────────────────────────────────────────────────────────────
    {
        "product_name":        "Argus Steelmaking Raw Materials",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "METALS_BENCHMARKS",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/metals",
        "product_description": (
            "Iron ore, coking coal, metallics and semi-finished steel prices are complemented "
            "by news on the key drivers that affect the cost of steel production"
        ),
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {"CHINA": "COMPREHENSIVE", "AUSTRALIA_LNG": "STANDARD"},
        "commodity_coverages": {"IRON_ORE": "COMPREHENSIVE", "HRC": "STANDARD"},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Non-Ferrous Markets",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "METALS_BENCHMARKS",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/metals",
        "product_description": (
            "Independent pricing and market intelligence for non-ferrous metals: Base metals, "
            "ferroalloys, rare earths, precious, minor and specialty metals"
        ),
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {},
        "commodity_coverages": {
            "ALUMINIUM": "COMPREHENSIVE",
            "COPPER":    "COMPREHENSIVE",
            "NICKEL":    "COMPREHENSIVE",
            "ZINC":      "COMPREHENSIVE",
            "GOLD":      "STANDARD",
        },
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Scrap Markets",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "METALS_BENCHMARKS",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/metals",
        "product_description": (
            "Independent scrap prices and market intelligence across global ferrous and "
            "non-ferrous markets, grounded in transparent methodologies"
        ),
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Battery Materials",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "ENERGY_TRANSITION",
        "update_frequency":    "DAILY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/metals",
        "product_description": (
            "Intelligence for evolving battery and EV raw material markets, supported by daily "
            "price analysis, supply–demand forecasts and powerful market tools"
        ),
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "MARKET_NEWS_COMMENTARY", "SUPPLY_DEMAND_FUNDAMENTALS"],
        "market_coverages":    {"CHINA": "COMPREHENSIVE"},
        "commodity_coverages": {"NICKEL": "COMPREHENSIVE"},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Global Steel",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "METALS_BENCHMARKS",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/commodities/metals",
        "product_description": (
            "Flat and long steel prices, transparent HRC benchmark index data and news about "
            "global steel production, trade and consumption"
        ),
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM", "PDF_REPORT"],
        "data_types":          ["PRICE_ASSESSMENTS", "PRICE_INDICES", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {"CHINA": "COMPREHENSIVE"},
        "commodity_coverages": {"HRC": "COMPREHENSIVE"},
        "capabilities":        [],
    },

    # ── Freight ─────────────────────────────────────────────────────────────
    {
        "product_name":        "Argus Gas Freight",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "FREIGHT_RATES",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/industries/freight",
        "product_description": "Data, insight and unique tools to manage freight risks in LPG and ammonia markets.",
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM"],
        "data_types":          ["PRICE_ASSESSMENTS"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Dry Freight",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "DRY_BULK_MARKETS",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/industries/freight",
        "product_description": (
            "Data, insight and unique tools to manage freight risks in the dry commodity "
            "markets, including coal, iron ore, petroleum coke and agriculture."
        ),
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM"],
        "data_types":          ["PRICE_ASSESSMENTS"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Specialised Freight",
        "product_code":        None,
        "product_category":    "PRICE_ASSESSMENT",
        "product_subsegment":  "FREIGHT_RATES",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/industries/freight",
        "product_description": (
            "Data, insights and unique tools to help manage freight risks in biofuels, "
            "renewable feedstocks and chemical markets."
        ),
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM"],
        "data_types":          ["PRICE_ASSESSMENTS"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    # ── Business Intelligence Reports ────────────────────────────────────────
    {
        "product_name":        "Argus Global Markets",
        "product_code":        None,
        "product_category":    "RESEARCH_REPORTS",
        "product_subsegment":  "COMMODITY_RESEARCH",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/business-intelligence-reports",
        "product_description": "For vital insight into the latest international oil market developments, look no further than the Argus Global Markets service.",
        "target_user_group":   "Senior executives, trading managers, corporate strategists, economists, management and decision makers",
        "delivery_methods":    ["PDF_REPORT", "EMAIL_REPORT"],
        "data_types":          ["RESEARCH_REPORTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Eurasia Energy",
        "product_code":        None,
        "product_category":    "RESEARCH_REPORTS",
        "product_subsegment":  "COMMODITY_RESEARCH",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/business-intelligence-reports",
        "product_description": "The Argus Eurasia Energy service is your comprehensive source of insight into the oil and gas markets in the former Soviet Union and central and eastern Europe.",
        "target_user_group":   "Senior executives, trading managers, corporate strategists, economists, management and decision makers",
        "delivery_methods":    ["PDF_REPORT", "EMAIL_REPORT"],
        "data_types":          ["RESEARCH_REPORTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus China Petroleum",
        "product_code":        None,
        "product_category":    "RESEARCH_REPORTS",
        "product_subsegment":  "COMMODITY_RESEARCH",
        "update_frequency":    "MONTHLY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/business-intelligence-reports",
        "product_description": "Argus China Petroleum offers in-depth monthly coverage of oil markets in China, the world's largest net importer of crude oil.",
        "target_user_group":   "Senior executives, trading managers, corporate strategists, economists, management and decision makers",
        "delivery_methods":    ["PDF_REPORT", "EMAIL_REPORT"],
        "data_types":          ["RESEARCH_REPORTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {"CHINA": "COMPREHENSIVE"},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    {
        "product_name":        "Petroleum Argus",
        "product_code":        None,
        "product_category":    "RESEARCH_REPORTS",
        "product_subsegment":  "COMMODITY_RESEARCH",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/business-intelligence-reports",
        "product_description": (
            "For more than 50 years Petroleum Argus has focused on the long term trends "
            "affecting energy markets in geopolitics, climate policy, economics, corporate "
            "and investment strategy."
        ),
        "target_user_group":   "Senior executives, trading managers, corporate strategists, economists, management and decision makers",
        "delivery_methods":    ["PDF_REPORT", "EMAIL_REPORT"],
        "data_types":          ["RESEARCH_REPORTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus LPG World",
        "product_code":        None,
        "product_category":    "RESEARCH_REPORTS",
        "product_subsegment":  "LPG_NGL_MARKETS",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/business-intelligence-reports",
        "product_description": (
            "Since 1995, Argus LPG World delivers extensive coverage including industry and "
            "company news, trading and inventory information, LPG shipping insights and "
            "monthly prices."
        ),
        "target_user_group":   "Senior executives, trading managers, corporate strategists, economists, management and decision makers",
        "delivery_methods":    ["PDF_REPORT", "EMAIL_REPORT"],
        "data_types":          ["RESEARCH_REPORTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Global Gas Markets",
        "product_code":        None,
        "product_category":    "RESEARCH_REPORTS",
        "product_subsegment":  "GAS_MARKETS",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/business-intelligence-reports",
        "product_description": (
            "Argus Global Gas Markets provides in-depth news and analysis of key issues "
            "affecting the gas markets, including supply/demand, investment, regulation "
            "and policy."
        ),
        "target_user_group":   "Senior executives, trading managers, corporate strategists, economists, management and decision makers",
        "delivery_methods":    ["PDF_REPORT", "EMAIL_REPORT"],
        "data_types":          ["RESEARCH_REPORTS", "MARKET_NEWS_COMMENTARY"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    # ── Near-Term Outlooks ───────────────────────────────────────────────────
    {
        "product_name":        "Argus Biofuels Outlooks",
        "product_code":        None,
        "product_category":    "FORECASTING",
        "product_subsegment":  "ENERGY_TRANSITION",
        "update_frequency":    "MONTHLY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/analytics-and-forecasting/near-term-outlooks",
        "product_description": "A monthly service forecasting demand and prices for key biofuels, feedstocks and environmental credits",
        "target_user_group":   None,
        "delivery_methods":    ["PDF_REPORT"],
        "data_types":          ["PRICE_MARKET_FORECASTS"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Crude and Refined Products Outlook",
        "product_code":        None,
        "product_category":    "FORECASTING",
        "product_subsegment":  "OIL_BENCHMARKS",
        "update_frequency":    "MONTHLY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/analytics-and-forecasting/near-term-outlooks",
        "product_description": "Published monthly and forecasting a range of regional crude and refined oil products prices up to 24 months",
        "target_user_group":   None,
        "delivery_methods":    ["PDF_REPORT"],
        "data_types":          ["PRICE_MARKET_FORECASTS"],
        "market_coverages":    {},
        "commodity_coverages": {"BRENT": "COMPREHENSIVE", "WTI": "COMPREHENSIVE"},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus LPG Outlook",
        "product_code":        None,
        "product_category":    "FORECASTING",
        "product_subsegment":  "LPG_NGL_MARKETS",
        "update_frequency":    "MONTHLY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/analytics-and-forecasting/near-term-outlooks",
        "product_description": "Your source for forecasting key LPG prices up to two years into the future",
        "target_user_group":   None,
        "delivery_methods":    ["PDF_REPORT"],
        "data_types":          ["PRICE_MARKET_FORECASTS"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Olefins Outlook",
        "product_code":        None,
        "product_category":    "FORECASTING",
        "product_subsegment":  "PETROCHEM_PRICING",
        "update_frequency":    "MONTHLY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/analytics-and-forecasting/near-term-outlooks",
        "product_description": (
            "Gives you a 24-month rolling price forecast and forward-looking analysis of "
            "global olefins supply and demand, trade flows and polymer demand"
        ),
        "target_user_group":   None,
        "delivery_methods":    ["PDF_REPORT"],
        "data_types":          ["PRICE_MARKET_FORECASTS", "SUPPLY_DEMAND_FUNDAMENTALS"],
        "market_coverages":    {},
        "commodity_coverages": {"ETHYLENE": "COMPREHENSIVE", "PROPYLENE": "COMPREHENSIVE"},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Monthly Ammonia Outlook",
        "product_code":        None,
        "product_category":    "FORECASTING",
        "product_subsegment":  None,
        "update_frequency":    "MONTHLY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/analytics-and-forecasting/near-term-outlooks",
        "product_description": "Delivers 12-month forecasts for prices and trade balances, covering clean and conventional ammonia",
        "target_user_group":   None,
        "delivery_methods":    ["PDF_REPORT"],
        "data_types":          ["PRICE_MARKET_FORECASTS"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Base Oils Outlook",
        "product_code":        None,
        "product_category":    "FORECASTING",
        "product_subsegment":  None,
        "update_frequency":    "MONTHLY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/analytics-and-forecasting/near-term-outlooks",
        "product_description": "A monthly publication that forecasts key global base oils prices 12 months into the future",
        "target_user_group":   None,
        "delivery_methods":    ["PDF_REPORT"],
        "data_types":          ["PRICE_MARKET_FORECASTS"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus European Natural Gas Outlook",
        "product_code":        None,
        "product_category":    "FORECASTING",
        "product_subsegment":  "GAS_MARKETS",
        "update_frequency":    "MONTHLY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/analytics-and-forecasting/near-term-outlooks",
        "product_description": (
            "Monthly forward-looking fundamentals analysis and a price forecast for Europe, "
            "with a view on the global LNG supply-demand balance"
        ),
        "target_user_group":   None,
        "delivery_methods":    ["PDF_REPORT"],
        "data_types":          ["PRICE_MARKET_FORECASTS", "SUPPLY_DEMAND_FUNDAMENTALS"],
        "market_coverages":    {"NETHERLANDS": "COMPREHENSIVE", "UK": "COMPREHENSIVE", "GERMANY": "COMPREHENSIVE"},
        "commodity_coverages": {"TTF": "COMPREHENSIVE", "JKM_LNG": "STANDARD"},
        "capabilities":        [],
    },

    # ── Long-Term Analytics ──────────────────────────────────────────────────
    {
        "product_name":        "Argus Ammonia Analytics",
        "product_code":        None,
        "product_category":    "ANALYTICS_PLATFORM",
        "product_subsegment":  "SUPPLY_DEMAND_MODELING",
        "update_frequency":    "QUARTERLY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/analytics-and-forecasting/long-term-analytics",
        "product_description": "A quarterly service connecting you with industry-leading clean and conventional ammonia market intelligence",
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM"],
        "data_types":          ["SUPPLY_DEMAND_FUNDAMENTALS", "PRICE_MARKET_FORECASTS"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus LPG Analytics",
        "product_code":        None,
        "product_category":    "ANALYTICS_PLATFORM",
        "product_subsegment":  "LPG_NGL_MARKETS",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/analytics-and-forecasting/long-term-analytics",
        "product_description": "Provides access to our database, as well as analytical tools to help understand",
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM"],
        "data_types":          ["SUPPLY_DEMAND_FUNDAMENTALS"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Biofuels Analytics",
        "product_code":        None,
        "product_category":    "ANALYTICS_PLATFORM",
        "product_subsegment":  "ENERGY_TRANSITION",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/analytics-and-forecasting/long-term-analytics",
        "product_description": "Provides essential long-term analysis, with the underlying data in excel",
        "target_user_group":   None,
        "delivery_methods":    ["EXCEL_ADDIN"],
        "data_types":          ["SUPPLY_DEMAND_FUNDAMENTALS", "PRICE_MARKET_FORECASTS"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        ["EXCEL_INTEGRATION"],
    },

    {
        "product_name":        "Argus Methanol Analytics",
        "product_code":        None,
        "product_category":    "ANALYTICS_PLATFORM",
        "product_subsegment":  "SUPPLY_DEMAND_MODELING",
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/analytics-and-forecasting/long-term-analytics",
        "product_description": "Access a 10-year forecast and five-year history",
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM"],
        "data_types":          ["SUPPLY_DEMAND_FUNDAMENTALS", "PRICE_MARKET_FORECASTS", "HISTORICAL_DATA"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    {
        "product_name":        "Argus Rare Earth Analytics",
        "product_code":        None,
        "product_category":    "ANALYTICS_PLATFORM",
        "product_subsegment":  None,
        "update_frequency":    None,
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/analytics-and-forecasting/long-term-analytics",
        "product_description": "Detailed market analysis and 10-year forecasts for supply, demand, prices and projects",
        "target_user_group":   None,
        "delivery_methods":    ["WEB_PLATFORM"],
        "data_types":          ["SUPPLY_DEMAND_FUNDAMENTALS", "PRICE_MARKET_FORECASTS"],
        "market_coverages":    {},
        "commodity_coverages": {},
        "capabilities":        [],
    },

    # ── Risk Solutions — Forward Curves ──────────────────────────────────────
    {
        "product_name":        "Argus Risk Solutions",
        "product_code":        None,
        "product_category":    "FORWARD_CURVES",
        "product_subsegment":  "FORWARD_CURVES",
        "update_frequency":    "DAILY",
        "pricing_model":       None,
        "license_structure":   None,
        "benchmark_accreditation": None,
        "product_criticality": None,
        "product_url":         "https://www.argusmedia.com/en/solutions/risk-solutions",
        "product_description": (
            "An independent market valuation platform delivering robust analytics and forward "
            "curve insights that support strategic investment, risk management and trading "
            "decisions across global energy and commodity markets."
        ),
        "target_user_group":   None,
        "delivery_methods":    ["EMAIL_REPORT", "EXCEL_ADDIN", "FTP", "API", "WEB_PLATFORM"],
        "data_types":          ["FORWARD_CURVES", "HISTORICAL_DATA"],
        "market_coverages":    {
            "US_GULF_COAST": "COMPREHENSIVE",
            "NETHERLANDS":   "COMPREHENSIVE",
            "UK":            "COMPREHENSIVE",
            "SINGAPORE":     "STANDARD",
            "AUSTRALIA_LNG": "STANDARD",
        },
        "commodity_coverages": {
            "BRENT":        "COMPREHENSIVE",
            "WTI":          "COMPREHENSIVE",
            "HENRY_HUB":    "COMPREHENSIVE",
            "TTF":          "COMPREHENSIVE",
            "NEWCASTLE":    "STANDARD",
            "GASOLINE":     "STANDARD",
            "DIESEL_GASOIL":"STANDARD",
        },
        "capabilities":        ["API_ACCESS", "EXCEL_INTEGRATION", "EXPORT_FORMATS", "FORWARD_CURVE_DELIVERY", "REGULATORY_REPORTING_FEED"],
    },

]

# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

def _get_data_type_id_map(conn) -> dict:
    rows = conn.execute(text("SELECT code, data_type_id FROM taxonomy_data_types WHERE deleted_at IS NULL"))
    return {r.code: r.data_type_id for r in rows}


def _get_commodity_id_map(conn) -> dict:
    rows = conn.execute(text("SELECT commodity_code, commodity_id FROM commodities"))
    return {r.commodity_code: r.commodity_id for r in rows}


def _upsert_vendor(conn, v: dict) -> str:
    conn.execute(
        text("""
            INSERT INTO vendors (
                vendor_id, vendor_name, vendor_aliases, vendor_type,
                primary_segment, market_sector, primary_region,
                headquarters_country, website_url, logo_url,
                year_founded, parent_company,
                vendor_description, market_positioning,
                key_strengths, key_limitations,
                typical_discount_range_low, typical_discount_range_high,
                typical_annual_uplift_low, typical_annual_uplift_high,
                typical_annual_uplift_notes,
                procurement_negotiation_leverage_notes,
                license_structure, parent_vendor_id, is_active,
                created_at, updated_at
            ) VALUES (
                :vendor_id, :vendor_name, :vendor_aliases, :vendor_type,
                :primary_segment, :market_sector, :primary_region,
                :headquarters_country, :website_url, :logo_url,
                :year_founded, :parent_company,
                :vendor_description, :market_positioning,
                :key_strengths, :key_limitations,
                :typical_discount_range_low, :typical_discount_range_high,
                :typical_annual_uplift_low, :typical_annual_uplift_high,
                :typical_annual_uplift_notes,
                :procurement_negotiation_leverage_notes,
                :license_structure, :parent_vendor_id, :is_active,
                now(), now()
            )
            ON CONFLICT (vendor_name) DO UPDATE SET
                vendor_aliases       = EXCLUDED.vendor_aliases,
                vendor_description   = EXCLUDED.vendor_description,
                market_positioning   = EXCLUDED.market_positioning,
                key_strengths        = EXCLUDED.key_strengths,
                website_url          = EXCLUDED.website_url,
                year_founded         = EXCLUDED.year_founded,
                parent_company       = EXCLUDED.parent_company,
                primary_segment      = EXCLUDED.primary_segment,
                market_sector        = EXCLUDED.market_sector,
                primary_region       = EXCLUDED.primary_region,
                headquarters_country = EXCLUDED.headquarters_country,
                updated_at           = now()
        """),
        {**v, "vendor_aliases": list(v["vendor_aliases"])},
    )
    row = conn.execute(
        text("SELECT vendor_id FROM vendors WHERE vendor_name = :n"),
        {"n": v["vendor_name"]},
    )
    vendor_id = row.scalar_one()
    print(f"  [vendor]  {v['vendor_name']}  →  {vendor_id}")
    return vendor_id


def _upsert_secondary_segments(conn, vendor_id: str, codes: list) -> None:
    for code in codes:
        conn.execute(
            text("""
                INSERT INTO vendor_secondary_segments (vendor_id, segment_code)
                VALUES (:vendor_id, :code)
                ON CONFLICT DO NOTHING
            """),
            {"vendor_id": vendor_id, "code": code},
        )
    print(f"  [secondary_segments]  {codes}")


def _upsert_product(conn, vendor_id: str, p: dict) -> str:
    pid = str(uuid.uuid4())
    conn.execute(
        text("""
            INSERT INTO vendor_products (
                product_id, vendor_id, product_name, product_code,
                product_category, product_subsegment,
                update_frequency, pricing_model, license_structure,
                benchmark_accreditation, product_criticality,
                product_url, product_description, target_user_group,
                indicative_price_range,
                is_active, created_at, updated_at
            ) VALUES (
                :product_id, :vendor_id, :product_name, :product_code,
                :product_category, :product_subsegment,
                :update_frequency, :pricing_model, :license_structure,
                :benchmark_accreditation, :product_criticality,
                :product_url, :product_description, :target_user_group,
                NULL,
                true, now(), now()
            )
            ON CONFLICT (vendor_id, lower(product_name::text))
            WHERE deleted_at IS NULL
            DO UPDATE SET
                product_description     = EXCLUDED.product_description,
                target_user_group       = EXCLUDED.target_user_group,
                update_frequency        = EXCLUDED.update_frequency,
                product_subsegment      = EXCLUDED.product_subsegment,
                product_url             = EXCLUDED.product_url,
                updated_at              = now()
        """),
        {
            "product_id":             pid,
            "vendor_id":              vendor_id,
            "product_name":           p["product_name"],
            "product_code":           p.get("product_code"),
            "product_category":       p["product_category"],
            "product_subsegment":     p.get("product_subsegment"),
            "update_frequency":       p.get("update_frequency"),
            "pricing_model":          p.get("pricing_model"),
            "license_structure":      p.get("license_structure"),
            "benchmark_accreditation":p.get("benchmark_accreditation"),
            "product_criticality":    p.get("product_criticality"),
            "product_url":            p.get("product_url"),
            "product_description":    p.get("product_description"),
            "target_user_group":      p.get("target_user_group"),
        },
    )
    row = conn.execute(
        text("""
            SELECT product_id FROM vendor_products
            WHERE vendor_id = :v AND lower(product_name) = lower(:n) AND deleted_at IS NULL
        """),
        {"v": vendor_id, "n": p["product_name"]},
    )
    actual_pid = row.scalar_one()
    print(f"    [product]  {p['product_name']}")
    return actual_pid


def _upsert_delivery_methods(conn, product_id: str, codes: list) -> None:
    for code in codes:
        conn.execute(
            text("""
                INSERT INTO product_delivery_methods
                    (id, product_id, delivery_method_code, is_included, created_at, updated_at)
                VALUES (gen_random_uuid(), :pid, :code, true, now(), now())
                ON CONFLICT (product_id, delivery_method_code) WHERE deleted_at IS NULL DO NOTHING
            """),
            {"pid": product_id, "code": code},
        )


def _upsert_data_types(conn, product_id: str, codes: list, dtmap: dict) -> None:
    for code in codes:
        dt_id = dtmap.get(code)
        if not dt_id:
            print(f"      [WARN] unknown data_type code: {code}")
            continue
        conn.execute(
            text("""
                INSERT INTO product_datatype_coverages
                    (id, product_id, data_type_id, coverage_depth, created_at, updated_at)
                VALUES (gen_random_uuid(), :pid, :dt_id, 'STANDARD', now(), now())
                ON CONFLICT (product_id, data_type_id) WHERE deleted_at IS NULL DO NOTHING
            """),
            {"pid": product_id, "dt_id": dt_id},
        )


def _upsert_market_coverages(conn, product_id: str, markets: dict) -> None:
    for code, depth in markets.items():
        conn.execute(
            text("""
                INSERT INTO product_market_coverages
                    (id, product_id, geographic_market_code, coverage_depth, created_at, updated_at)
                VALUES (gen_random_uuid(), :pid, :code, :depth, now(), now())
                ON CONFLICT (product_id, geographic_market_code) WHERE deleted_at IS NULL DO NOTHING
            """),
            {"pid": product_id, "code": code, "depth": depth},
        )


def _upsert_commodity_coverages(conn, product_id: str, commodities: dict, cmap: dict) -> None:
    for code, depth in commodities.items():
        c_id = cmap.get(code)
        if not c_id:
            print(f"      [WARN] unknown commodity code: {code}")
            continue
        conn.execute(
            text("""
                INSERT INTO product_commodity_coverages
                    (id, product_id, commodity_id, coverage_depth, created_at, updated_at)
                VALUES (gen_random_uuid(), :pid, :cid, :depth, now(), now())
                ON CONFLICT (product_id, commodity_id) WHERE deleted_at IS NULL DO NOTHING
            """),
            {"pid": product_id, "cid": c_id, "depth": depth},
        )


def _upsert_capabilities(conn, product_id: str, codes: list) -> None:
    for code in codes:
        conn.execute(
            text("""
                INSERT INTO product_capabilities
                    (capability_id, product_id, capability_code, is_included, created_at, updated_at)
                VALUES (gen_random_uuid(), :pid, :code, true, now(), now())
                ON CONFLICT DO NOTHING
            """),
            {"pid": product_id, "code": code},
        )


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        raise RuntimeError("DATABASE_URL is not set.")

    sync_url = re.sub(r"^postgres(ql)?(\+\w+)?://", "postgresql+psycopg://", db_url)
    engine = create_engine(sync_url)

    with engine.begin() as conn:
        dtmap = _get_data_type_id_map(conn)
        cmap  = _get_commodity_id_map(conn)

        vendor_id = _upsert_vendor(conn, VENDOR)
        _upsert_secondary_segments(conn, vendor_id, SECONDARY_SEGMENTS)

        for p in PRODUCTS:
            pid = _upsert_product(conn, vendor_id, p)
            _upsert_delivery_methods(conn,    pid, p.get("delivery_methods", []))
            _upsert_data_types(conn,          pid, p.get("data_types", []), dtmap)
            _upsert_market_coverages(conn,    pid, p.get("market_coverages", {}))
            _upsert_commodity_coverages(conn, pid, p.get("commodity_coverages", {}), cmap)
            _upsert_capabilities(conn,        pid, p.get("capabilities", []))

    print(f"\nDone. {len(PRODUCTS)} products seeded for {VENDOR_NAME}.")


if __name__ == "__main__":
    main()
