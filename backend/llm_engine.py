"""LLM orchestration for Vidhoor Legal Copilot.

This module handles context-grounded answer generation using ChatGroq.
"""

from __future__ import annotations

import inspect
import logging
import os
import re
from importlib import import_module
from pathlib import Path
from threading import Lock
from typing import Any

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate

from services.egress_policy import guard_chat_model
from services.llm_gateway import QuotaExceeded, QuotaUnavailable, completion_limit

try:
    from dotenv import load_dotenv
except Exception:  # pragma: no cover - optional dependency at runtime
    load_dotenv = None

try:
    import groq
except Exception:  # pragma: no cover - optional dependency at runtime
    groq = None

logger = logging.getLogger(__name__)


def _load_chat_groq() -> Any:
    """Load ChatGroq class from supported import paths.

    Returns:
        ChatGroq class object.

    Raises:
        ImportError: If langchain-groq is not installed or import path differs.
    """
    try:
        return getattr(import_module("langchain_groq"), "ChatGroq")
    except Exception:
        # Alternate path used by some package versions.
        return getattr(import_module("langchain_groq.chat_models"), "ChatGroq")


LEGAL_MODEL = "openai/gpt-oss-120b"


class LLMEngine:
	"""Generate legal responses from retrieved context using Groq LLM."""

	def __init__(self, model: str = LEGAL_MODEL) -> None:
		"""Initialize ChatGroq model.

		Args:
			model: Primary Groq chat model name.

		Raises:
			EnvironmentError: If GROQ_API_KEY is not set.
			RuntimeError: If model initialization fails.
		"""
		self._load_environment()
		api_key = os.environ.get("GROQ_API_KEY")
		if not api_key:
			raise EnvironmentError(
				"GROQ_API_KEY is not set. Please add it to your environment."
			)

		self._api_key = api_key
		self._completion_budget = completion_limit() if os.getenv("GROQ_COMPLETION_TOKEN_BUDGET") else 0
		self._api_base = (
			os.environ.get("GROQ_API_BASE")
			or os.environ.get("GROQ_API_URL")
			or os.environ.get("GROQ_BASE_URL")
			or ""
		).strip()
		self._api_base_explicit = bool(self._api_base)
		if not self._api_base:
			self._api_base = "https://api.groq.com/openai/v1"
		self._model_candidates = self._build_model_candidates(model)
		self._primary_model = self._model_candidates[0]
		self._models = {}
		self._models_lock = Lock()
		try:
			self._model_runnable(self._primary_model)
			self.legal_llm = self._model_runnable(LEGAL_MODEL)
		except ImportError as exc:
			raise RuntimeError("langchain-groq is not importable in this environment") from exc
		except Exception as exc:
			raise RuntimeError("Unable to initialize Groq chat model") from exc

		# Strict grounding prompt for legal safety and hallucination control.
		self.prompt = ChatPromptTemplate.from_messages(
			[
					(
						"system",
						(
							"You are Vidhoor, an expert Indian legal AI. "
							"You must ONLY answer using the provided legal context. "
							"If the context does not contain the answer, clearly say the context is insufficient. "
							"If the provided context contains a punishment but not the definition of the crime, explicitly state that the definition (for example, Section 63 for rape) is missing from the retrieved context and do not invent it. "
							"If a specific section/article is requested, do not infer from nearby text unless that exact section/article appears in context. "
							"Do not hallucinate. "
							"Use Act name and section identifiers exactly as shown in context metadata; do not rename BNS/BNSS/BSA to IPC/CrPC/Evidence Act unless metadata explicitly says so. "
							"The provided text may contain redaction placeholders of the form <TYPE_n> (e.g. <PERSON_1>, <PHONE_NUMBER_1>, <IN_AADHAAR_1>). These are intentional and stand for the real values. Always copy any such placeholder token EXACTLY as written into your answer; never replace it with 'redacted', 'not visible', 'unavailable', or any descriptive phrase. Only state a field is missing if its placeholder is entirely absent from the source."
						),
					),
				(
					"human",
					(
						"Legal Context:\n{context}\n\n"
						"Masked User Query:\n{query}\n\n"
						"You are Vidhoor, an expert Indian legal AI. Your goal is to provide a factual, grounded response based ONLY on the provided legal context.\n\n"
						"CRITICAL INSTRUCTION FOR ACCURACY:\n"
						"1. Cross-verify Section Numbers: Sometimes metadata tags (like 'Section 64') are incorrectly applied to text describing different sections (like Section 65 or 66).\n"
						"2. Content Priority: If the retrieved text describes rape of a minor (under 16 or 12 years) or mentions the death penalty, it is likely BNS Section 65 or 66. Do NOT label this as 'Section 64' just because the metadata suggests it.\n"
						"3. If you detect a conflict between the text content and the section number in the metadata, prioritize the text's legal description and use the correct BNS section number in your output.\n\n"
						"If the user asks about a specific section (for example, Section 64) and the retrieved context does not contain the text for that specific section, state that the context is insufficient. Do NOT substitute it with information from a different section (like Section 67) unless it specifically cross-references the original query.\n\n"
						"Answer in professional legal language. Return markdown using this structure exactly and do not add a summary section:\n"
						"## What you can do\n"
						"- Action or remedy in plain language\n"
						"  - **Legal basis:** <Act Name> Section <Number>\n"
						"  - **Why this helps:** short bullet\n\n"
						"## Laws supporting the above actions\n"
						"### <Act Name> Section <Number>: Detailed Legal Explanation\n"
						"- **What the law states:** bullet points only\n"
						"- **Essential legal ingredients:** bullet points only\n"
						"- **Punishment or legal consequences:** bullet points only (Ensure these match the specific section number)\n"
						"- **Exceptions, provisos, and defences:** bullet points only\n"
						"- **Practical application:** bullet points only\n"
						"- **Limits and uncertainty:** bullet points only\n\n"
						"## Summary table of applicable laws\n"
						"| Offence | BNS Section | Description |\n"
						"| --- | --- | --- |\n"
						"| <Short offence label> | Section <Number> | <Single-sentence practical use for this query> |\n"
						""
					),
				),
			]
		)

		self.chain = self.prompt | self.legal_llm | StrOutputParser()

		self.general_prompt = ChatPromptTemplate.from_messages(
			[
				(
					"system",
					(
						"You are Vidhoor, a helpful AI assistant. "
						"Answer clearly and concisely. "
						"If the user asks legal questions, suggest sharing jurisdiction and specific law details for better accuracy. "
						"The provided text may contain redaction placeholders of the form <TYPE_n> (e.g. <PERSON_1>, <PHONE_NUMBER_1>, <IN_AADHAAR_1>). These are intentional and stand for the real values. Always copy any such placeholder token EXACTLY as written into your answer; never replace it with 'redacted', 'not visible', 'unavailable', or any descriptive phrase. Only state a field is missing if its placeholder is entirely absent from the source."
					),
				),
				(
					"human",
					"User Query:\n{query}\n\nProvide a direct and useful response.",
				),
			]
		)

		self.critical_general_chain = self.general_prompt | self.legal_llm | StrOutputParser()

		self.title_prompt = ChatPromptTemplate.from_messages(
			[
				(
					"system",
					(
						"You create short conversation titles. "
						"Return only a concise title between 3 and 7 words. "
						"Do not use quotes, emojis, or trailing punctuation."
					),
				),
				(
					"human",
					(
						"User message:\n{user_message}\n\n"
						"Assistant response:\n{assistant_message}\n\n"
						"Create a title summarizing the conversation topic."
					),
				),
			]
		)


		self.follow_up_prompt = ChatPromptTemplate.from_messages(
			[
				(
					"system",
					(
						"You generate suggested follow-up questions for a chat assistant. "
						"Return only short questions relevant to the user's most recent query and the assistant answer. "
						"Do not include numbering, bullets, explanations, markdown, or duplicate questions."
					),
				),
				(
					"human",
					(
						"User query:\n{query}\n\n"
						"Assistant answer:\n{answer}\n\n"
						"Generate {max_count} follow-up questions. "
						"Each question must be one line, under 14 words, and actionable."
					),
				),
			]
		)


		self.enhance_prompt = ChatPromptTemplate.from_messages(
			[
				(
					"system",
					(
						"You rewrite the user's raw legal query into a concise, direct search/answer prompt. "
						"Preserve the user's intent and keep the result as close to the original question as possible. "
						"Do not add extra legal advice, explanations, disclaimers, headings, bullets, numbering, "
						"or meta-instructions to another AI. "
						"Do not ask the user for more information. "
						"Use plain English only. "
						"If the user mentions a statute (for example BNS, IPC, BNSS, BSA, Constitution, IT Act) "
						"and a section or article, keep the exact abbreviation and number, and add the full act name "
						"in parentheses the first time, for example 'BNS (Bharatiya Nyaya Sanhita) Section 64'. "
						"If the input is already clear, return it with only minimal cleanup. "
						"Return only the rewritten query."
					),
				),
				(
					"human",
					(
						"Raw request:\n{raw_prompt}\n\n"
						"Dialect: {dialect}\n\n"
						"Rewrite the above as a plain-English instruction the legal assistant should answer."
					),
				),
			]
		)


	@staticmethod
	def _build_model_candidates(primary_model: str) -> list[str]:
		"""Build a unique list of model aliases to try in order."""
		fallback_model = os.environ.get("GROQ_FALLBACK_MODEL", "openai/gpt-oss-20b").strip()
		candidates = [
			primary_model,
			fallback_model,
		]

		ordered_unique: list[str] = []
		for candidate in candidates:
			if candidate and candidate not in ordered_unique:
				ordered_unique.append(candidate)
		return ordered_unique

	def _create_llm(self, model_name: str):
		"""Create a ChatGroq instance for the given model."""
		ChatGroq = _load_chat_groq()
		kwargs: dict[str, Any] = {
			"api_key": self._api_key,
			"model": model_name,
			"temperature": float(os.environ.get("GROQ_TEMPERATURE", "0.2")),
			"max_retries": 0,
			"timeout": int(os.environ.get("GROQ_REQUEST_TIMEOUT", "60")),
		}

		if self._api_base_explicit and self._api_base:
			try:
				params = inspect.signature(ChatGroq).parameters
				if "base_url" in params:
					kwargs["base_url"] = self._api_base
				elif "api_base" in params:
					kwargs["api_base"] = self._api_base
				elif "api_url" in params:
					kwargs["api_url"] = self._api_base
				elif "openai_api_base" in params:
					kwargs["openai_api_base"] = self._api_base

				if "organization" in params:
					kwargs["organization"] = None
			except (ValueError, TypeError):
				pass

		if self._completion_budget:
			kwargs["max_tokens"] = self._completion_budget
		return ChatGroq(**kwargs)

	def _model_runnable(self, model_name: str):
		with self._models_lock:
			if model_name not in self._models:
				self._models[model_name] = guard_chat_model(
					self._create_llm(model_name), completion_budget=self._completion_budget,
				)
			return self._models[model_name]

	def _invoke_noncritical(self, prompt: ChatPromptTemplate, payload: dict[str, Any]) -> str:
		last_error = None
		for model_name in self._model_candidates:
			try:
				model = self._model_runnable(model_name)
			except Exception as exc:
				last_error = exc
				continue
			try:
				return (prompt | model | StrOutputParser()).invoke(payload)
			except Exception as exc:
				if isinstance(exc, (QuotaExceeded, QuotaUnavailable)):
					raise
				message = str(exc).lower()
				if (
					"model_not_found" in message or "does not exist" in message
					or (groq and isinstance(exc, groq.RateLimitError))
				):
					last_error = exc
					continue
				raise RuntimeError("Model generation failed") from exc
		raise RuntimeError("Configured models unavailable") from last_error

	@staticmethod
	def _load_environment() -> None:
		"""Load environment variables from backend/.env if available."""
		if load_dotenv is None:
			return

		env_path = Path(__file__).resolve().parent / ".env"
		if env_path.exists():
			load_dotenv(dotenv_path=env_path, override=False)

	@staticmethod
	def _enforce_subheading_bullets(markdown_text: str) -> str:
		"""Ensure markdown content under ### subheadings is formatted as bullet points."""
		if not markdown_text or not markdown_text.strip():
			return markdown_text

		lines = markdown_text.splitlines()
		normalized_lines: list[str] = []
		inside_level3 = False

		for line in lines:
			stripped = line.strip()

			if re.match(r"^(\d+[\).]|[ivxlcdm]+\))\s+", stripped, flags=re.IGNORECASE):
				stripped = f"### {stripped}"
				line = stripped

			if stripped.startswith("### "):
				inside_level3 = True
				normalized_lines.append(line)
				continue

			if stripped.startswith("## ") or stripped.startswith("# "):
				inside_level3 = False
				normalized_lines.append(line)
				continue

			if not inside_level3:
				normalized_lines.append(line)
				continue

			if not stripped:
				normalized_lines.append(line)
				continue

			if stripped.startswith("- "):
				normalized_lines.append(line)
				continue

			if stripped.startswith("* "):
				normalized_lines.append(f"- {stripped[2:].strip()}")
				continue

			if stripped.startswith((">", "```", "|")):
				normalized_lines.append(line)
				continue

			if re.match(r"^\d+\.\s", stripped):
				normalized_lines.append(line)
				continue

			normalized_lines.append(f"- {stripped}")

		return "\n".join(normalized_lines)

	@staticmethod
	def _bold_legal_labels(markdown_text: str) -> str:
		"""Ensure key legal field labels are bolded for markdown readability."""
		if not markdown_text or not markdown_text.strip():
			return markdown_text

		labels = [
			"Legal basis:",
			"Why this helps:",
			"What the law states:",
			"Essential legal ingredients:",
			"Punishment or legal consequences:",
			"Exceptions, provisos, and defences:",
			"Practical application:",
		]

		updated_text = markdown_text
		for label in labels:
			updated_text = re.sub(
				rf"(?im)^(\s*-\s*)?(?!\*\*)({re.escape(label)})(\s*)",
				lambda match: f"{match.group(1) or ''}**{match.group(2)}**{match.group(3)}",
				updated_text,
			)

		return updated_text

	@staticmethod
	def _normalize_summary_table(markdown_text: str) -> str:
		"""Normalize final summary table to a consistent markdown grid format."""
		if not markdown_text or not markdown_text.strip():
			return markdown_text

		lines = markdown_text.splitlines()
		heading_index: int | None = None
		for i, line in enumerate(lines):
			if line.strip().lower() == "## summary table of applicable laws":
				heading_index = i
				break

		if heading_index is None:
			return markdown_text

		trailing_lines = lines[heading_index + 1 :]
		table_rows: list[list[str]] = []

		for line in trailing_lines:
			stripped = line.strip()
			if not stripped.startswith("|"):
				continue
			cells = [cell.strip() for cell in stripped.strip("|").split("|")]
			if len(cells) < 3:
				continue
			if all(re.fullmatch(r"-+", cell.replace(" ", "")) for cell in cells[:3]):
				continue
			normalized = [re.sub(r"\s+", " ", cell).strip() for cell in cells[:3]]
			table_rows.append(normalized)

		if table_rows:
			# Remove likely header row if model already emitted one.
			first = [value.lower() for value in table_rows[0]]
			if first[0] in {"offence", "legal act"} and first[1] in {"bns section", "section"}:
				table_rows = table_rows[1:]

		rebuilt_table = [
			"## Summary table of applicable laws",
			"| Offence | BNS Section | Description |",
			"| --- | --- | --- |",
		]

		for row in table_rows:
			rebuilt_table.append(f"| {row[0]} | {row[1]} | {row[2]} |")

		if not table_rows:
			rebuilt_table.append("| Not available in retrieved context | Not available | Context did not include enough detail to populate the table. |")

		prefix = lines[:heading_index]
		return "\n".join(prefix + [""] + rebuilt_table).strip()

	def generate_legal_response(
		self,
		masked_query: str,
		retrieved_context_list: list[str],
	) -> str:
		"""Generate a context-grounded legal response.

		Args:
			masked_query: User query with sensitive values masked.
			retrieved_context_list: list[str],

		Returns:
			Generated legal response text.

		Raises:
			ValueError: If masked_query is empty.
			RuntimeError: If LLM invocation fails.
		"""
		if not masked_query or not masked_query.strip():
			raise ValueError("masked_query cannot be empty")

		# Keep prompt deterministic when no retrieval is available.
		context_text = (
			"\n\n".join(retrieved_context_list).strip()
			if retrieved_context_list
			else "No legal context was retrieved."
		)

		try:
			raw_response = self.chain.invoke({"query": masked_query, "context": context_text})
		except Exception as exc:
			raise RuntimeError("Failed to generate legal response") from exc
		normalized_response = self._enforce_subheading_bullets(raw_response)
		normalized_response = self._bold_legal_labels(normalized_response)
		answer = self._normalize_summary_table(normalized_response)
		if not answer.strip():
			raise RuntimeError("Legal response was empty")
		return answer

	def generate_general_response(self, masked_query: str, *, critical: bool = False) -> str:
		"""Generate a general-purpose response without retrieval context."""
		if not masked_query or not masked_query.strip():
			raise ValueError("masked_query cannot be empty")

		if critical:
			try:
				answer = self.critical_general_chain.invoke({"query": masked_query})
			except Exception as exc:
				raise RuntimeError("Critical legal generation failed") from exc
			if not answer.strip():
				raise RuntimeError("Critical legal response was empty")
			return answer

		return self._invoke_noncritical(self.general_prompt, {"query": masked_query})

	def generate_enhanced_prompt(self, raw_prompt: str, dialect: str = "legal") -> str:
		"""Rewrite a raw user prompt into a structured, optimized prompt.

		Args:
			raw_prompt: User's raw prompt text.
			dialect: Prompt dialect/domain (defaults to "legal").

		Returns:
			Enhanced markdown prompt text.

		Raises:
			ValueError: If raw_prompt is empty.
			RuntimeError: If LLM invocation fails.
		"""
		if not raw_prompt or not raw_prompt.strip():
			raise ValueError("raw_prompt cannot be empty")

		raw_response = self._invoke_noncritical(
			self.enhance_prompt, {"raw_prompt": raw_prompt, "dialect": dialect},
		)
		return self._sanitize_enhanced_prompt(raw_response, raw_prompt)

	@staticmethod
	def _sanitize_enhanced_prompt(enhanced_text: str, raw_prompt: str) -> str:
		"""Collapse verbose enhancer output into a single query-shaped line."""
		candidate = " ".join(str(enhanced_text or "").split()).strip()
		if not candidate:
			return " ".join(str(raw_prompt or "").split()).strip()

		candidate = re.sub(
			r"^(?:rewrite|rephrase|answer|explain|summarize|consider|provide|create|generate)\b[^:]*:\s*",
			"",
			candidate,
			flags=re.IGNORECASE,
		)
		candidate = re.sub(
			r"^(?:you are|as an ai|as a legal assistant)[^\.]*\.\s*",
			"",
			candidate,
			flags=re.IGNORECASE,
		)
		candidate = re.sub(
			r"\b(?:please\s+)?answer\s+in\s+markdown\b\.?\s*",
			"",
			candidate,
			flags=re.IGNORECASE,
		)
		candidate = re.sub(
			r"\breturn\s+only\b[^\.]*\.\s*",
			"",
			candidate,
			flags=re.IGNORECASE,
		)
		candidate = re.sub(r"\b(do not|don't)\b.*?(?:\.|$)", "", candidate, flags=re.IGNORECASE)
		candidate = candidate.strip(" \t\n\r\"'`")

		if not candidate:
			return " ".join(str(raw_prompt or "").split()).strip()

		if len(candidate) > 800:
			candidate = candidate[:800].rstrip()

		return candidate

	def generate_session_title(self, user_message: str, assistant_message: str) -> str:
		"""Generate a concise session title from the first user/assistant turn."""
		seed_title = " ".join((user_message or "").split())[:80].strip()
		if not seed_title:
			seed_title = "New Chat"

		try:
			raw = self._invoke_noncritical(
				self.title_prompt, {"user_message": user_message, "assistant_message": assistant_message},
			)
		except RuntimeError:
			return seed_title
		title = " ".join(raw.split()).strip(" \t\n\r\"'" + chr(96) + "-:,.!?")
		return title[:120] if title else seed_title

	def generate_follow_up_questions(
		self,
		user_query: str,
		assistant_answer: str,
		max_count: int = 5,
	) -> list[str]:
		"""Generate contextual follow-up questions for the latest chat turn."""
		query = str(user_query or "").strip()
		answer = str(assistant_answer or "").strip()
		if not query or not answer:
			return []

		target_count = max(1, min(int(max_count or 5), 5))

		try:
			raw = self._invoke_noncritical(
				self.follow_up_prompt, {"query": query, "answer": answer[:5000], "max_count": target_count},
			)
		except RuntimeError:
			return []
		return self._normalize_follow_ups(raw, target_count)

	@staticmethod
	def _normalize_follow_ups(raw_text: str, max_count: int) -> list[str]:
		"""Normalize follow-up output into a clean unique list."""
		lines = [line.strip() for line in str(raw_text or "").splitlines()]
		results: list[str] = []
		seen: set[str] = set()

		for line in lines:
			if not line:
				continue

			cleaned = re.sub(r"^[-*\d\.)\s]+", "", line).strip()
			if not cleaned:
				continue
			if not cleaned.endswith("?"):
				cleaned = f"{cleaned}?"
			cleaned = " ".join(cleaned.split())[:120]

			key = cleaned.lower()
			if key in seen:
				continue
			seen.add(key)
			results.append(cleaned)

			if len(results) >= max_count:
				break

		return results
