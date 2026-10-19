
---
name: codebase-documentation
description: Analyze a codebase and generate technical documentation with Mermaid diagrams. Use when asked to document a project's inputs, outputs, data flow, workflow, and main logic.
---

# Codebase Documentation

## Objective

Analyze only the `agentic_model_monitor/` directory.

Generate one Markdown file:
`agentic_model_monitor/docs/system_overview.md`

## Steps

1. Inspect the codebase.
2. Identify inputs and outputs, including data formats and destinations.
3. Trace data flow and transformations.
4. Explain the end-to-end execution workflow.
5. Document the main algorithms and decision logic.
6. Include Mermaid diagrams where they improve understanding.
7. Reference relevant source files and functions.

## Constraints

- Do not modify application code.
- Do not invent functionality.
- Do not analyze unrelated project directories.
- Distinguish implemented functionality from planned functionality.
- Generate only one documentation file.
- Verify documentation against the source code.
