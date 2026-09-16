# ImBesideYou Assignment - Task Mining and Automation Proposal

Recover business processes from raw desktop operation logs,
identify automation candidates, and build a working prototype.

## Author
Meet Moondra

IIT Guwahati - School of Interdisciplinary Studies and Sustainability,

M.Tech Robotics and AI Engineering
meet.moondra@iitg.ac.in

## Setup
1. python3 -m venv venv, then source venv/bin/activate
2. pip install -r requirements.txt, then playwright install chromium
3. Place extracted dataset_a/ and dataset_b/ under task-mining-data/AI_Engineer/
   (not tracked in git - see .gitignore)

## Structure
- src/segmentation/ - Step 1: event to activity to case segmentation
- src/analysis/ - Step 2: process mining analysis (pm4py)
- src/automation/ - Step 3: automation prototype
- docs/WORKLOG.md - daily progress log
