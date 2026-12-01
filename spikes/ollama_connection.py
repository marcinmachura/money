import json
import requests
import sys
# how to open reverse tunnel to ollama
# ssh -N -R 11433:127.0.0.1:11434 mmachura@192.168.0.91

OLLAMA_URL = "http://127.0.0.1:11433/api/chat"
#MODEL = "llama3:8b"
MODEL = "qwen3:8b"

def chat():
    print(f"Rozpoczęto czat z modelem {MODEL} (Ollama URL: http://127.0.0.1:11434/).")
    print("Wpisz 'wyjscie', 'exit' lub 'quit' aby zakończyć.\n")
    
    messages = []
    
    while True:
        try:
            user_input = input("Ty: ")
        except (KeyboardInterrupt, EOFError):
            print("\nZakończono.")
            break
            
        if user_input.lower() in ['wyjscie', 'exit', 'quit']:
            print("Zakończono.")
            break
            
        if not user_input.strip():
            continue
            
        messages.append({"role": "user", "content": user_input})
        
        payload = {
            "model": MODEL,
            "messages": messages,
            "stream": True # Używamy strumieniowania, żeby odpowiedzi pojawiały się płynnie
        }
        
        try:
            response = requests.post(OLLAMA_URL, json=payload, stream=True)
            response.raise_for_status()
            
            print("Ollama: ", end="", flush=True)
            bot_content = ""
            
            for line in response.iter_lines():
                if line:
                    decoded_line = line.decode('utf-8')
                    chunk = json.loads(decoded_line)
                    content = chunk.get("message", {}).get("content", "")
                    bot_content += content
                    print(content, end="", flush=True)
            
            print("\n")
            
            # Zapisujemy odpowiedź asystenta w historii, żeby model pamiętał kontekst
            messages.append({"role": "assistant", "content": bot_content})
            
        except requests.exceptions.ConnectionError:
            print(f"\n[Błąd] Nie można połączyć się z Ollama na adresie {OLLAMA_URL}.")
            print("Upewnij się, że serwer Ollama jest uruchomiony.\n")
            messages.pop() # Usuwamy ostatnią wiadomość usera, bo nie została przetworzona
        except Exception as e:
            print(f"\n[Błąd]: {e}\n")
            messages.pop()

if __name__ == "__main__":
    chat()
