from openai import OpenAI

client = OpenAI(base_url="http://localhost:11434/v1",
                api_key="ollama")

response = client.chat.completions.create(
    model="llama3.2:3b",
    temperature=0,
    messages=[{"role": "user",
               "content": "Reply with exactly: hello from CIT 4823"}],
)
print(response.choices[0].message.content)
print("input tokens:", response.usage.prompt_tokens,
      "output tokens:", response.usage.completion_tokens)
