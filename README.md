Session Generator Bot (safe local-generation design)
The Telegram bot distributes local_generator.py. Users authenticate on their own device. The bot does not request or receive API hashes, login codes, 2FA passwords, or session strings.
Railway deployment
1. Push this repository to GitHub.
2. Create a Railway project and deploy from the GitHub repository.
3. Add Railway Variables:

BOT_TOKEN = token from BotFather

ADMIN_ID = your numeric Telegram user ID
4. Deploy. The service runs python main.py.
Railway's persistent volume is recommended if you want the SQLite user list to survive redeployments. Set DB_PATH to a path inside that mounted volume, for example /data/users.sqlite3.
User-side generation
Users download local_generator.py from the bot, then on their own trusted computer:
python -m pip install -r requirements.txt
python local_generator.py
The script asks for the user's own API ID, API Hash, phone, login code and (if enabled) 2FA password locally. It prints the requested session string only in the local terminal. Never send it to the bot or anyone else.
Security
A session string is a bearer credential that can grant account access. Keep it private. Use a trusted, malware-free device. Do not save it in cloud notes, public repositories, screenshots or chat messages. If exposed, terminate the session from Telegram Settings > Devices / Active Sessions.
This project intentionally does not implement server-side collection, storage, forwarding or logging of session strings or login credentials.