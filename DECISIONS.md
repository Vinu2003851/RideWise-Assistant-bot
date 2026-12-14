# Decisions

## Three main decisions
1. **Access control in code, not in the prompt.** A session is bound to a role and customer ID. Customer tools ignore any other ID and hide other customers' bookings, so prompt injection cannot widen access.
2. **Calculations in Python.** Refunds, late fees, battery fees and GST are deterministic, tested and configured in one file. The LLM only picks tools and explains. Cross-check against the data: penalties match on all 1,369 completed bookings; refunds match on 175 of 177 cancellations (B-1709 and B-1729 have no refund recorded).
3. **Whole policy text in the prompt.** Five short documents do not need retrieval, and this avoids missing the clause that matters. Image-only tables were transcribed by hand.

## Rejected
- Vector database / RAG: extra moving parts, and it would miss the image-only tables.
- LLM-written SQL for customers: one bad query leaks data.
- LangChain or multi-agent setups: more to debug and explain, no clear gain here.

## Where it fails or is weak
- Role selection is not authentication.
- Agent SQL answers depend on the model writing a correct query.
- Removal of injected instructions is pattern-based; the real protection is the access control.
- Policy text and `config.py` must be kept in step by hand.
- Free-text answers are not automatically checked against tool results.
- "Now" is a fixed snapshot time by default.

## With one more week
Real login, an evaluation set of question/answer pairs, automatic checking of figures in replies, audit logs, streaming replies, and policy versions loaded with effective dates.
