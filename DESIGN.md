---
version: "1.0"
name: "ParcelPilot Support Console"
description: "A merged B2B logistics AI support tool design system combining Admiralty structure, Gridlight typography and KPI metrics, Stoke live metrics, and Aqua Gel contextual chips."
colors:
  primary: "#1AA0A8"
  secondary: "#173049"
  tertiary: "#5E7386"
  neutral: "#FFFFFF"
  background: "#F6EFDD"
  surface: "#FFFFFF"
  text-primary: "#173049"
  text-secondary: "#5E7386"
  border: "#173049"
  accent: "#1AA0A8"
  status:
    green: "#3F8A5C"
    amber: "#D69A3B"
    red: "#C65A3F"
    gray: "#9CA3AF"
typography:
  display-lg:
    fontFamily: "Playfair Display"
    fontSize: "76px"
    fontWeight: 900
    lineHeight: "65.36px"
    letterSpacing: "-0.01em"
  body-md:
    fontFamily: "Inter"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: "20px"
  label-md:
    fontFamily: "SFMono-Regular"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: "16px"
    letterSpacing: "0.05em"
    textTransform: "uppercase"
spacing:
  base: "4px"
  card-padding: "16px"
  section-padding: "24px"
components:
  masthead: "Gridlight pattern: Live status badge + context line."
  sidebar: "Admiralty pattern: Persistent left (~320px) list+detail skeleton."
  stat_card: "Gridlight pattern: Big serif number, label above, status pill below."
  live_metrics: "Stoke pattern: Vertical stack in dashboard card."
  footer: "Stoke pattern: Bottom system-status footprint."
  chat_thread: "Aqua Gel inspired: Tool-result chips as numeric membrane readouts in rounded cards."
---

## Overview
A high-trust, functional B2B interface for ParcelPilot Support.
The design builds upon Admiralty's layout constraints, injected with Gridlight's authoritative typography for KPIs, Stoke's compact live metrics, and Aqua Gel's precise contextual tool readouts.

## Color System
Base palette is anchored by Admiralty (Teal primary, Deep Navy neutral, Warm Cream background).
Semantic status colors are applied strictly to badges/pills and alert highlights:
- **Green**: Resolved / On-track / Confirmed
- **Amber**: SLA-approaching / Needs review / Low-confidence
- **Red**: Breached / Escalated / Conflict detected
- **Gray**: Deprecated / Stale / Low-trust

## Typography
- **Headings / KPI Numbers**: Playfair Display (from Gridlight).
- **Body / Chat / Table Content**: Inter (from Stoke/AzureChain).
- **Meta / Labels / Pills**: SFMono-Regular or similar monospace (from Gridlight).

## Structural Base
Admiralty's List + Detail Skeleton:
- **Left Sidebar**: ~320px persistent list (Tickets on Chat screen, Flagged Issues on Dashboard).
- **Main Panel**: Right-side primary content area.
- **Rhythm**: 4px base cadence with Admiralty card paddings.

## Shared Components
- **Masthead**: Gridlight style header strip at the very top.
- **KPI Row**: Gridlight's 4-stat layout for the admin dashboard.
- **Live Metrics & Footer**: Stoke's dashboard integrations.
- **Tool Result Chips**: Aqua Gel's membrane readout style, positioned under bot messages.
