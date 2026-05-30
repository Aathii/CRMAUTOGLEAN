from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

client = OpenAI()

print("Ask me anything. Type 'exit' to quit.\n")

while True:
    question = input("You: ")

    if question.lower() == "exit":
        break

    response = client.responses.create(
    model="gpt-5",
    input=f"""
You are a gym membership sales assistant for Aathii from Fitness Connection.

Create a short, friendly follow-up text for this situation:
{question}

Rules:
- Sound natural, not robotic
- Keep it under 60 words
- Ask one clear next-step question
- Sign off with: Aathii Fitness Connection
"""
)
    

    print("AI:", response.output_text, "\n")