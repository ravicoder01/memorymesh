import os

from dotenv import load_dotenv
from groq import Groq

load_dotenv()

client = Groq()
MODEL = os.getenv("GROQ_MODEL")