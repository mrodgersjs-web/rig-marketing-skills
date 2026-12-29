---
name: ai-ad-studio
description: "When the user wants a static ad they can edit, or asks to make a Facebook, Instagram or Meta ad from product photos and a one-line brief, to split a finished ad into layers, or for an AdCreative.ai or Canva-style ad maker: layered static ads, editable AI ads, product ads for a sale or a holiday. Deploys AI Ad Studio on Graphed: Claude plans the copy and layout, Nano Banana makes a text-free scene with the real product, and the app splits it into a clean background, a product cutout and live text layers (headline, benefits, CTA) in a browser editor that exports a PNG. About 10 credits an ad: say the cost and get a yes before the first one. For ad ideas from a brand's Ad Library, see static-ads; for competitors' ads, see ad-spy. Also /graphed:ai-ad-studio."
argument-hint: "[product images + brief, e.g. \"~/Desktop/wallet.jpg, Ridge Facebook ad for Christmas, 4:5\" | a flat ad to split]"
---

# AI ad studio (`ai-ad-studio`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/ai-ad-studio/SKILL.md](../../../skills/ai-ad-studio/SKILL.md)
- **Portability Tier**: Tier 2 (`hosted-app`)
- **Default Specialist Bot**: `grokobot-ads`
- **Gate-D Risk Class**: `spend` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product transformfit --skill ai-ad-studio --goal "Draft 3 layered 4:5 static ads highlighting Coach James zero-tracker privacy"
```

Read `../../../skills/ai-ad-studio/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).
