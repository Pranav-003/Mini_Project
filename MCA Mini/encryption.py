# encryption.py
from cryptography.fernet import Fernet
import os

KEY_FILE = "secret.key"

def load_key():
    """Load the key from a file, or generate one if it doesn't exist."""
    if os.path.exists(KEY_FILE):
        with open(KEY_FILE, "rb") as f:
            key = f.read()
    else:
        key = Fernet.generate_key()
        with open(KEY_FILE, "wb") as f:
            f.write(key)
    return key

# Load or generate the key
KEY = load_key()
cipher = Fernet(KEY)

def encrypt(data: str) -> str:
    """Encrypt a string and return a string."""
    return cipher.encrypt(data.encode()).decode()

def decrypt(data: str) -> str:
    """Decrypt a string and return a string."""
    return cipher.decrypt(data.encode()).decode()
