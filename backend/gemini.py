import os
import re
from dataclasses import dataclass

import requests


@dataclass
class LocalAIResponse:
    text: str


class LocalAIModel:
    """Compatibility wrapper for existing code that calls model.generate_content()."""

    def __init__(self, worker):
        self.worker = worker

    def generate_content(self, prompt, generation_config=None):
        text = self.worker._generate(
            prompt,
            self.worker._fallback_from_prompt(prompt),
            generation_config=generation_config,
        )
        return LocalAIResponse(text=text)


class GeminiWorker:
    """
    Offline-first AI worker.

    AgentX no longer requires Gemini or any external AI API key. If Ollama is
    running locally, this worker uses it. If not, it falls back to deterministic
    local writing templates so proposals, work output, delivery messages, and
    live dashboard chat still function.
    """

    def __init__(self):
        self.ollama_url = os.getenv(
            "OLLAMA_URL",
            "http://127.0.0.1:11434/api/generate",
        )
        self.local_model = os.getenv("LOCAL_AI_MODEL", "llama3.1:8b")
        self.timeout = float(os.getenv("LOCAL_AI_TIMEOUT", "6"))
        self.model = LocalAIModel(self)

    def _ask_ollama(self, prompt, generation_config=None):
        options = {
            "temperature": 0.7,
            "num_predict": 700,
        }
        if isinstance(generation_config, dict):
            if "temperature" in generation_config:
                options["temperature"] = generation_config["temperature"]
            if "max_output_tokens" in generation_config:
                options["num_predict"] = generation_config["max_output_tokens"]

        try:
            response = requests.post(
                self.ollama_url,
                json={
                    "model": self.local_model,
                    "prompt": prompt,
                    "stream": False,
                    "options": options,
                },
                timeout=self.timeout,
            )
            response.raise_for_status()
            data = response.json()
            text = (data.get("response") or "").strip()
            return text if len(text) >= 10 else ""
        except Exception as exc:
            print(f"[LOCAL AI] Offline template used: {exc}", flush=True)
            return ""

    def _generate(self, prompt, fallback, generation_config=None):
        text = self._ask_ollama(prompt, generation_config=generation_config)
        if text:
            return text
        return fallback

    def _clean_title(self, title):
        title = re.sub(r"\s+", " ", str(title or "")).strip()
        return title[:120] or "this project"

    def _fallback_from_prompt(self, prompt):
        text = str(prompt or "")
        lower = text.lower()

        if "live system data" in lower:
            return self._fallback_chat(text)
        if "proposal" in lower:
            title = self._extract_after(text, "Job:") or "your project"
            return self._proposal_template(title)
        if "cold emails" in lower:
            return self.write_cold_emails("the project", 5)
        if "python script" in lower:
            return self.write_python_script("the requested automation")
        if "product description" in lower:
            return self.write_product_description("the product")
        if "delivery message" in lower:
            return self.write_client_message("the completed work")
        if "svg logo" in lower:
            return self.generate_logo_svg("AgentX")
        return self.write_blog_post("the requested topic")

    def _extract_after(self, text, marker):
        if marker not in text:
            return ""
        value = text.split(marker, 1)[1].splitlines()[0].strip()
        return self._clean_title(value)

    def _proposal_template(self, title):
        title = self._clean_title(title)
        return (
            f"I can help you complete {title} with clear communication, fast turnaround, "
            "and polished final work. I have handled similar writing, research, and "
            "automation tasks where the client needed clean structure, accurate details, "
            "and a result ready to publish or use immediately. I will confirm the goal, "
            "deliver a strong first version, and make quick refinements if needed. "
            "Available to start today."
        )

    def write_proposal(self, title, description=""):
        title = self._clean_title(title)
        details = self._clean_title(description or title)
        fallback = self._proposal_template(title)
        prompt = f"""
You are an expert freelancer.
Write a winning proposal for this job.

Job: {title}
Details: {details}

Rules:
- First line must hook the client
- Show you understand their problem
- Give 1 specific example of similar work
- Keep it under 120 words
- End with: Available to start today.
- Sound like a real human expert
- Do NOT mention AI

Write the proposal:
"""
        text = self._generate(
            prompt,
            fallback,
            generation_config={"temperature": 0.9, "max_output_tokens": 300},
        )
        return text if len(text) >= 30 else fallback

    def write_blog_post(self, topic):
        topic = self._clean_title(topic)
        fallback = f"""# {topic}

## Introduction
{topic} matters because people need practical, reliable information they can use quickly. This article explains the core ideas, the benefits, and the steps needed to get a useful result.

## Why It Matters
A strong approach starts with understanding the goal, the audience, and the expected outcome. Clear writing, accurate details, and simple structure make the final piece easier to read and more valuable.

## Key Points
1. Define the main problem before writing.
2. Use specific examples instead of vague claims.
3. Keep each section focused on one useful idea.
4. End with a clear next step for the reader.

## Practical Recommendations
Start with a short outline, gather the most relevant facts, and write in a direct professional tone. Review the final draft for clarity, repetition, grammar, and flow before delivery.

## Conclusion
With the right structure and a clear message, {topic} can become a useful, polished piece of content that helps the reader make a decision or take action.
"""
        prompt = (
            f"Write a polished 700 word SEO article for this freelance task: {topic}. "
            "Use a clear title, short intro, 4 useful sections, and a concise conclusion."
        )
        return self._generate(prompt, fallback)

    def write_cold_emails(self, topic, count=10, goal=None):
        topic = self._clean_title(topic)
        count = max(1, min(int(count or 10), 20))
        emails = []
        for i in range(1, count + 1):
            emails.append(
                f"{i}. Subject: Quick idea for {topic}\n\n"
                f"Hi,\n\n"
                f"I noticed an opportunity around {topic}. I can help create a clear, practical result "
                "that saves time and is ready to use quickly. If this is still a priority, I can start "
                "today and send the first version for review.\n\n"
                "Best,\n"
                "AgentX"
            )
        fallback = "\n\n---\n\n".join(emails)
        prompt = (
            f"Write {count} persuasive cold emails for this freelance task: {topic}. "
            "Number each email, keep each under 120 words, and separate with ---."
        )
        return self._generate(prompt, fallback)

    def write_python_script(self, task):
        task = self._clean_title(task)
        fallback = f'''"""
Python script for: {task}

This starter script is ready to adapt to the client's exact input files,
website, or workflow.
"""

from pathlib import Path


def run():
    print("Starting task: {task}")
    output_dir = Path("output")
    output_dir.mkdir(exist_ok=True)
    result_file = output_dir / "result.txt"
    result_file.write_text("Task completed successfully.\\n", encoding="utf-8")
    print(f"Saved result to {{result_file}}")


if __name__ == "__main__":
    try:
        run()
    except Exception as exc:
        print(f"Error: {{exc}}")
'''
        prompt = (
            f"Write a complete, runnable Python script for: {task}. "
            "Include setup notes, comments, input validation, and error handling."
        )
        return self._generate(prompt, fallback)

    def write_product_description(self, product, features="", audience=""):
        product = self._clean_title(product)
        fallback = (
            f"{product}\n\n"
            "Make a stronger first impression with a clear, benefit-focused description designed "
            "to help customers understand the value quickly. This product is presented with a "
            "clean explanation, practical use cases, and a confident purchase-focused close.\n\n"
            "Key benefits:\n"
            "- Clear value for the customer\n"
            "- Simple, professional language\n"
            "- Built around trust, usefulness, and action\n\n"
            "A smart choice for buyers who want quality, clarity, and dependable results."
        )
        prompt = (
            f"Write a compelling product description for: {product}. "
            "Include a short headline, benefits, and a purchase-focused close."
        )
        return self._generate(prompt, fallback)

    def write_client_message(self, context):
        context = self._clean_title(context)
        fallback = (
            f"Hi, I completed the work for {context} and it is ready for your review. "
            "I focused on clarity, usefulness, and a polished final result. Please take a look, "
            "and I will be happy to make any reasonable revisions you need."
        )
        prompt = (
            f"Write a short professional delivery message for completed freelance work: {context}. "
            "Mention that the work is ready for review and revisions are welcome."
        )
        return self._generate(prompt, fallback)

    def generate_logo_svg(self, company, style="modern minimal"):
        company = self._clean_title(company)
        initial = re.sub(r"[^A-Za-z0-9]", "", company[:1]).upper() or "A"
        fallback = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
            '<rect width="100" height="100" rx="16" fill="#111827"/>'
            '<circle cx="50" cy="50" r="34" fill="#00ff88"/>'
            f'<text x="50" y="63" text-anchor="middle" font-family="Arial" '
            f'font-size="42" font-weight="700" fill="#07120c">{initial}</text>'
            "</svg>"
        )
        prompt = (
            f"Create a simple valid SVG logo for {company}. Style: {style}. "
            "Return only SVG markup, no markdown fences."
        )
        return self._generate(prompt, fallback)

    def _fallback_chat(self, prompt):
        earned = self._find_value(prompt, r"Earned this week:\s*\$([0-9.]+)", "0.00")
        eth = self._find_value(prompt, r"ETH balance:\s*([0-9.]+)", "0.000000")
        jobs = self._find_value(prompt, r"Total jobs found:\s*([0-9]+)", "0")
        proposals = self._find_value(prompt, r"Proposals written:\s*([0-9]+)", "0")
        hours = self._find_value(prompt, r"Hours until deadline:\s*([0-9]+)h", "0")
        task = self._find_value(prompt, r"Current task:\s*(.+)", "scanning for new jobs")
        return (
            f"Right now I am {task}. I have found {jobs} jobs and written {proposals} "
            f"proposals. Your wallet balance is ${earned} with {eth} ETH. "
            f"There are about {hours} hours left to reach the $700 weekly goal."
        )

    def _find_value(self, text, pattern, default):
        match = re.search(pattern, text)
        if not match:
            return default
        return match.group(1).strip()
