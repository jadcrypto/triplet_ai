import os
from huggingface_hub import InferenceClient

HF_TOKEN = os.environ.get("HF_TOKEN")

# سنستخدم نموذج 72B الجبار، والمكتبة الحديثة ستتولى توجيهه للسيرفر الصحيح تلقائياً
client = InferenceClient(model="Qwen/Qwen2.5-72B-Instruct", token=HF_TOKEN)

def query_local(prompt: str, system: str = "", max_tokens: int = 1500) -> str:
    try:
        print("[*] Calling Hugging Face Official Client...", flush=True)
        
        if not HF_TOKEN:
            print("[!] ERROR: HF_TOKEN is missing!", flush=True)
            return ""

        response = client.chat_completion(
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": prompt}
            ],
            max_tokens=max_tokens,
            temperature=0.1
        )
        
        output = response.choices[0].message.content
        print(f"[+] LLM Success! ({len(output)} chars)", flush=True)
        return output
        
    except Exception as e:
        print(f"[!] Official Client Error: {str(e)}", flush=True)
        return ""