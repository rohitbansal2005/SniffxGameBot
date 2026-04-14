import httpx
import logging
from .config import Config

class AINarrator:
    @staticmethod
    async def generate_story(events: list[str]) -> str:
        if not Config.HUGGINGFACE_API_KEY:
            return "Hugging Face Key missing! Just imagine something funny happened."

        # THE ROAST PROMPT
        prompt = (
            "You are a sarcastic, funny narrator for a Mafia game who loves to roast the players. "
            "Below are player events from last night. Rewrite them into a funny, entertaining, "
            "and slightly disrespectful (roast style) story. Be witty and use funny emojis. "
            "Keep the names and results accurate. Max 100 words. "
            "Events:\n" + "\n".join(events)
        )

        # Using Mistral 7B via Hugging Face Inference API
        model_id = "mistralai/Mistral-7B-Instruct-v0.2"
        url = f"https://api-inference.huggingface.co/models/{model_id}"
        
        headers = {
            "Authorization": f"Bearer {Config.HUGGINGFACE_API_KEY}",
            "Content-Type": "application/json"
        }
        
        payload = {
            "inputs": f"<s>[INST] {prompt} [/INST]",
            "parameters": {
                "max_new_tokens": 200,
                "temperature": 0.8,
                "top_p": 0.9
            }
        }

        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(url, json=payload, headers=headers, timeout=15.0)
                if response.status_code == 200:
                    data = response.json()
                    # HF usually returns a list with generated_text
                    if isinstance(data, list) and 'generated_text' in data[0]:
                        text = data[0]['generated_text']
                        # Remove the prompt if it's mirrored
                        if "[/INST]" in text:
                            text = text.split("[/INST]")[-1].strip()
                        return text
                else:
                    logging.error(f"Hugging Face Error: {response.text}")
        except Exception as e:
            logging.error(f"Failed to generate story with Hugging Face: {e}")

        # Fallback if AI fails
        return "The AI was too busy roasting itself to write a story. Here's what happened:\n" + "\n".join(events)
