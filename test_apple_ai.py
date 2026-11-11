from ai_client import generate_text

config = {
    "ai_provider": "apple_fm",
    "ai_model": "system",
    "ai_base_url": ""
}

response = generate_text(
    config,
    "Explain what a Python function is in two sentences."
)

print("\nANTON — APPLE FOUNDATION MODELS\n")
print(response)
