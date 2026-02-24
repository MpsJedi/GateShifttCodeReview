# Claude Code Reviewer

Automated code review for GitLab merge requests using Claude AI.

## Features

- 🔍 **Thorough Code Review** - Claude analyzes your code for bugs, security issues, code quality, and best practices
- 💬 **Inline Comments** - Posts comments directly on the lines with issues
- 📝 **Summary Report** - Posts a summary comment with issue counts and verdict
- 🔀 **Auto-Merge** - Automatically merges MRs with no critical issues (optional)
- ⚙️ **Configurable** - Customize behavior via properties file
- 📋 **Extensible Prompts** - Add your own review guidelines in markdown files

## Quick Start

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure

Edit `config.properties`:

```properties
# Your Claude API key from https://console.anthropic.com/
CLAUDE_API_KEY=sk-ant-api03-xxxxx

# Your GitLab personal access token (needs 'api' scope)
GITLAB_TOKEN=glpat-xxxxx

# GitLab instance URL
GITLAB_URL=https://gitlab.com
```

### 3. Review an MR

```bash
python reviewer.py https://gitlab.com/your-group/your-project/-/merge_requests/123
```

## Configuration Options

| Option | Default | Description |
|--------|---------|-------------|
| `CLAUDE_API_KEY` | - | Your Anthropic API key |
| `CLAUDE_MODEL` | `claude-sonnet-4-20250514` | Claude model to use |
| `CLAUDE_MAX_TOKENS` | `4096` | Max response tokens |
| `GITLAB_TOKEN` | - | GitLab personal access token |
| `GITLAB_URL` | - | GitLab instance URL |
| `AUTO_MERGE` | `true` | Auto-merge if no critical issues |
| `POST_LINE_COMMENTS` | `true` | Post inline comments on issues |
| `POST_SUMMARY` | `true` | Post summary comment |
| `REVIEWER_NAME` | `Claude Code Reviewer` | Name shown in comments |
| `LOG_FILE` | `reviews.log` | Log file path |
| `LOG_LEVEL` | `INFO` | Logging level |

## CLI Options

```bash
python reviewer.py [OPTIONS] <MR_URL>

Options:
  --config, -c PATH    Path to config file (default: config.properties)
  --no-merge           Review only, don't auto-merge
  --no-comments        Don't post inline comments
  --dry-run            Review but don't post anything
```

## Customizing Review Guidelines

Add or modify markdown files in the `prompts/` directory:

- `review_guidelines.md` - Main review instructions and format
- `quality_checklist.md` - Quality checks checklist
- Add your own `.md` files for additional guidelines!

All markdown files in `prompts/` are automatically loaded and sent to Claude.

## Issue Severities

| Severity | Description | Blocks Merge? |
|----------|-------------|---------------|
| 🔴 CRITICAL | Security vulnerabilities, data loss, breaking changes | Yes |
| 🟡 WARNING | Bugs, logic errors, missing error handling | No |
| 🔵 INFO | Code improvements, suggestions | No |
| ⚪ MINOR | Formatting, small nitpicks | No |

## Example Output

```
============================================================
Review Complete: Feature/add-user-validation
Author: John Doe
Issues: 1 warning, 3 info, 2 minor
Action: merged
============================================================
```

## Troubleshooting

### "Invalid MR URL"
Make sure your URL follows the format:
`https://gitlab.com/group/project/-/merge_requests/123`

### "Failed to fetch MR"
- Check your `GITLAB_TOKEN` has `api` scope
- Verify the MR URL is correct and accessible

### "Claude review failed"
- Verify your `CLAUDE_API_KEY` is valid
- Check you have API credits remaining

## License

MIT
