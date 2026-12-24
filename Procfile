web: gunicorn --bind 0.0.0.0:8000 --workers 1 --threads 24 --timeout 90 --graceful-timeout 5 npp.web.app:app
leaderboard: python -m npp.leaderboard
