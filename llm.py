from langchain.chat_models import init_chat_model
from dotenv import load_dotenv
import os

load_dotenv(override=True)

if not os.getenv("GOOGLE_API_KEY"):
    raise ValueError("GOOGLE_API_KEY not found. Check your .env file.")

model_name = "gemini-3.5-flash-lite"
model = init_chat_model(
    model = model_name,
    model_provider='google_genai',
    temperature = 0.1  
)

if __name__ == '__main__':
    response = model.invoke("why ML??")
    print(response.content)




