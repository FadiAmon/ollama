import argparse
import pandas as pd
import requests
import json
import re
import os
from tqdm import tqdm

# --- CLI: Chunk file path ---
parser = argparse.ArgumentParser()
parser.add_argument('--input_csv', type=str, required=True, help="Path to the pre-split CSV chunk")
parser.add_argument('--ip_port', type=str, required=True, help="port and ip of the ollama server")
parser.add_argument('--model', type=str, required=True, help="LLM model name")
args = parser.parse_args()

input_csv = args.input_csv
ip_port = args.ip_port
model_name = args.model


url = f"http://{ip_port}/api/pull"
payload = {
    "model": model_name
}

# Make a POST request
response = requests.post(url, json=payload)

# Check the response
if response.status_code == 200:
    print("Response:", response)

url = f"http://{ip_port}/api/generate"


output_csv = "tweets_with_war_label.csv"
batch_size = 20

label_col = 'classifier_labeling_(0=Irrelevant or unknown, 1=Israel, 2=Hamas)'

# --- Load chunk ---
df = pd.read_csv(input_csv, encoding="utf-8-sig")

# --- Load already processed ---
try:
    processed_df = pd.read_csv(output_csv, encoding="utf-8-sig")
    processed_ids = set(processed_df["tweet_id"].astype(str))
    print(f"[{input_csv}] Loaded {len(processed_ids)} already processed tweets.")
except FileNotFoundError:
    processed_ids = set()
    print(f"[{input_csv}] No existing output file. Starting fresh.")

# --- Filter remaining ---
to_process = df[~df["tweet_id"].astype(str).isin(processed_ids)].copy()
to_process["war_related"] = None

print(f"[{input_csv}] {len(to_process)} tweets to process in batches of {batch_size}.")

# --- Prompt builder ---
def get_prompt(tweet):
    return f"""You are an analyst of online geopolitical discourse.
Decide if the given tweet is about the Israel-Hamas October 7, 2023 war.
# Tweet:
{tweet}
Answer one word exactly: "yes" if the tweet is about that war; otherwise "no"."""

# --- Extract yes/no ---
def extract_yes_no(full_text):
    match = re.search(r"(yes|no)\s*$", full_text.strip(), re.IGNORECASE)
    return match.group(1).capitalize() if match else "Error"

# --- Main loop ---
for start in range(0, len(to_process), batch_size):
    end = min(start + batch_size, len(to_process))
    batch = to_process.iloc[start:end].copy()

    for i, row in tqdm(batch.iterrows(), total=len(batch), desc=f"{input_csv} | {start}-{end}"):
        tweet = row["tweet_text"]
        prompt = get_prompt(tweet)

        try:
            response = requests.post(url, json={
                "model": model_name,
                "prompt": prompt,
                "temperature": 0.0
            })
            full_text = ""
            for line in response.text.splitlines():
                try:
                    data = json.loads(line)
                    if "response" in data:
                        full_text += data["response"].strip()
                except json.JSONDecodeError:
                    continue

            batch.at[i, "war_related"] = extract_yes_no(full_text)

        except Exception as e:
            print(f"[{input_csv}] Error on row {i}: {e}")
            batch.at[i, "war_related"] = "Error"

    # --- Save batch ---
    save_cols = ['tweet_id', 'tweet_text', 'tweet_url', label_col, 'war_related']
    write_header = not os.path.exists(output_csv)

    batch[save_cols].to_csv(
        output_csv,
        mode='a',
        header=write_header,
        index=False,
        encoding='utf-8-sig'
    )
    print(f"[{input_csv}] ✔️ Saved batch {start}-{end} to {output_csv}")

print(f"[{input_csv}] ✅ All done.")
