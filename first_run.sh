#!/bin/bash

# Ensure the script runs in the directory where the script is located
cd "$(dirname "$0")"

echo "========================================"
echo " Django Environment Setup and Seeding"
echo "========================================"

# 1. Create virtual environment
echo "[1/7] Creating virtual environment..."
python3 -m venv .venv
if [ $? -ne 0 ]; then
    echo ""
    echo "========================================"
    echo "Setup failed. Please check the errors above."
    echo "========================================"
    exit 1
fi

# 2. Activate virtual environment
echo "[2/7] Activating virtual environment..."
source .venv/bin/activate

# 3. Install dependencies
echo "[3/7] Installing requirements..."
pip install -r requirements.txt
if [ $? -ne 0 ]; then
    echo ""
    echo "========================================"
    echo "Setup failed. Please check the errors above."
    echo "========================================"
    exit 1
fi

# 4. Database migrations
echo "[4/7] Running database migrations..."
python manage.py makemigrations
if [ $? -ne 0 ]; then
    echo ""
    echo "========================================"
    echo "Setup failed. Please check the errors above."
    echo "========================================"
    exit 1
fi
python manage.py migrate
if [ $? -ne 0 ]; then
    echo ""
    echo "========================================"
    echo "Setup failed. Please check the errors above."
    echo "========================================"
    exit 1
fi

# 5. Custom seed command
echo "[5/7] Running custom seed command..."
python manage.py seed
if [ $? -ne 0 ]; then
    echo ""
    echo "========================================"
    echo "Setup failed. Please check the errors above."
    echo "========================================"
    exit 1
fi

# 6. Python shell seeds
echo "[6/7] Running Python shell seeds..."
python manage.py shell <<EOF
from modules.sales_force.seed import seed_statuses
seed_statuses(sender=None)

from modules.production.seed import seed_statuses
seed_statuses(sender=None)

from modules.social_leads.seed import seed_team_members
seed_team_members(sender=None)

from modules.inter_com.seed import seed_defaults
seed_defaults(sender=None)
EOF

if [ $? -ne 0 ]; then
    echo ""
    echo "========================================"
    echo "Setup failed. Please check the errors above."
    echo "========================================"
    exit 1
fi

# 7. Run development server
echo "[7/7] Starting development server..."
echo "========================================"
python manage.py runserver
