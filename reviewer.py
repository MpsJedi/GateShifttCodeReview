"""
Claude Code Reviewer - Automated MR Reviews
============================================
A Python tool that uses Claude AI to review GitLab merge requests.
"""

import os
import re
import json
import logging
import argparse
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass
from typing import Optional

import anthropic
import requests


# =============================================================================
# Configuration
# =============================================================================

@dataclass
class Config:
    """Configuration loaded from properties file."""
    claude_api_key: str
    claude_model: str
    claude_max_tokens: int
    gitlab_token: str
    gitlab_url: str
    auto_merge: bool
    post_line_comments: bool
    post_summary: bool
    reviewer_name: str
    log_file: str
    log_level: str

    @classmethod
    def load(cls, path: str = "config.properties") -> "Config":
        """Load configuration from properties file."""
        config = {}
        config_path = Path(path)
        
        if not config_path.exists():
            raise FileNotFoundError(f"Config file not found: {path}")
        
        with open(config_path, 'r') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    key, value = line.split('=', 1)
                    config[key.strip()] = value.strip()
        
        return cls(
            claude_api_key=config.get('CLAUDE_API_KEY', ''),
            claude_model=config.get('CLAUDE_MODEL', 'claude-sonnet-4-20250514'),
            claude_max_tokens=int(config.get('CLAUDE_MAX_TOKENS', '4096')),
            gitlab_token=config.get('GITLAB_TOKEN', ''),
            gitlab_url=config.get('GITLAB_URL', '').rstrip('/'),
            auto_merge=config.get('AUTO_MERGE', 'true').lower() == 'true',
            post_line_comments=config.get('POST_LINE_COMMENTS', 'true').lower() == 'true',
            post_summary=config.get('POST_SUMMARY', 'true').lower() == 'true',
            reviewer_name=config.get('REVIEWER_NAME', 'Claude Code Reviewer'),
            log_file=config.get('LOG_FILE', 'reviews.log'),
            log_level=config.get('LOG_LEVEL', 'INFO'),
        )


# =============================================================================
# Data Models
# =============================================================================

@dataclass
class ReviewIssue:
    """A single issue found during review."""
    severity: str  # CRITICAL, WARNING, INFO, MINOR
    file: str
    line: int
    message: str


@dataclass
class ReviewResult:
    """Result of a code review."""
    issues: list[ReviewIssue]
    should_merge: bool
    decline_reason: Optional[str]
    raw_response: str


# =============================================================================
# GitLab Client
# =============================================================================

class GitLabClient:
    """Client for GitLab API operations."""
    
    def __init__(self, config: Config):
        self.config = config
        self.base_url = f"{config.gitlab_url}/api/v4"
        self.headers = {
            "PRIVATE-TOKEN": config.gitlab_token,
            "Content-Type": "application/json"
        }
    
    def parse_mr_url(self, url: str) -> tuple[str, str]:
        """Parse MR URL to extract project path and MR IID."""
        # Format: https://gitlab.com/group/project/-/merge_requests/123
        pattern = r"https?://[^/]+/(.+)/-/merge_requests/(\d+)"
        match = re.match(pattern, url)
        if not match:
            raise ValueError(f"Invalid MR URL: {url}")
        return match.group(1), match.group(2)
    
    def get_mr(self, project_path: str, mr_iid: str) -> dict:
        """Get merge request details."""
        encoded_path = requests.utils.quote(project_path, safe='')
        url = f"{self.base_url}/projects/{encoded_path}/merge_requests/{mr_iid}"
        response = requests.get(url, headers=self.headers)
        response.raise_for_status()
        return response.json()
    
    def get_mr_changes(self, project_path: str, mr_iid: str) -> list[dict]:
        """Get merge request file changes (diffs)."""
        encoded_path = requests.utils.quote(project_path, safe='')
        url = f"{self.base_url}/projects/{encoded_path}/merge_requests/{mr_iid}/changes"
        response = requests.get(url, headers=self.headers)
        response.raise_for_status()
        return response.json().get('changes', [])
    
    def post_comment(self, project_path: str, mr_iid: str, body: str):
        """Post a general comment on the MR."""
        encoded_path = requests.utils.quote(project_path, safe='')
        url = f"{self.base_url}/projects/{encoded_path}/merge_requests/{mr_iid}/notes"
        response = requests.post(url, headers=self.headers, json={"body": body})
        response.raise_for_status()
    
    def post_line_comment(self, project_path: str, mr_iid: str, mr: dict,
                          file_path: str, line: int, body: str, changes: list[dict]) -> bool:
        """Post a comment on a specific line in the diff."""
        # Find the change for this file
        change = None
        for c in changes:
            if c.get('new_path') == file_path or c.get('old_path') == file_path:
                change = c
                break
        
        if not change:
            return False
        
        diff_refs = mr.get('diff_refs', {})
        if not diff_refs:
            return False
        
        encoded_path = requests.utils.quote(project_path, safe='')
        url = f"{self.base_url}/projects/{encoded_path}/merge_requests/{mr_iid}/discussions"
        
        payload = {
            "body": body,
            "position": {
                "base_sha": diff_refs.get('base_sha'),
                "start_sha": diff_refs.get('start_sha'),
                "head_sha": diff_refs.get('head_sha'),
                "position_type": "text",
                "new_path": change.get('new_path'),
                "new_line": line
            }
        }
        
        try:
            response = requests.post(url, headers=self.headers, json=payload)
            response.raise_for_status()
            return True
        except requests.exceptions.RequestException:
            return False
    
    def merge_mr(self, project_path: str, mr_iid: str) -> bool:
        """Merge the merge request."""
        encoded_path = requests.utils.quote(project_path, safe='')
        url = f"{self.base_url}/projects/{encoded_path}/merge_requests/{mr_iid}/merge"
        try:
            response = requests.put(url, headers=self.headers)
            response.raise_for_status()
            return True
        except requests.exceptions.RequestException:
            return False


# =============================================================================
# Claude Reviewer
# =============================================================================

class ClaudeReviewer:
    """Uses Claude AI to review code changes."""
    
    def __init__(self, config: Config):
        self.config = config
        self.client = anthropic.Anthropic(api_key=config.claude_api_key)
        self.guidelines = self._load_guidelines()
    
    def _load_guidelines(self) -> str:
        """Load review guidelines from prompts directory."""
        prompts_dir = Path(__file__).parent / "prompts"
        guidelines = ""
        
        for md_file in prompts_dir.glob("*.md"):
            with open(md_file, 'r', encoding='utf-8') as f:
                guidelines += f"\n\n# {md_file.stem}\n\n{f.read()}"
        
        return guidelines
    
    def _format_changes(self, changes: list[dict]) -> str:
        """Format file changes for the prompt."""
        output = []
        for change in changes:
            file_path = change.get('new_path', change.get('old_path', 'unknown'))
            diff = change.get('diff', '')
            if diff:
                output.append(f"\n=== {file_path} ===\n{diff}")
        return "\n".join(output)
    
    def _parse_response(self, response: str) -> ReviewResult:
        """Parse Claude's response into structured format."""
        issues = []
        
        # Parse issues: [SEVERITY] file:line - message
        pattern = r"\[(CRITICAL|WARNING|INFO|MINOR)\]\s*([^:]+):(\d+)\s*-\s*(.+)"
        for match in re.finditer(pattern, response):
            issues.append(ReviewIssue(
                severity=match.group(1),
                file=match.group(2).strip(),
                line=int(match.group(3)),
                message=match.group(4).strip()
            ))
        
        # Check verdict
        should_merge = True
        decline_reason = None
        
        if "VERDICT: DECLINE" in response:
            should_merge = False
            # Extract reason if present
            reason_match = re.search(r"VERDICT:\s*DECLINE\s*\n?Reason:\s*(.+)", response, re.IGNORECASE)
            if reason_match:
                decline_reason = reason_match.group(1).strip()
        
        # Also check for critical issues
        has_critical = any(i.severity == "CRITICAL" for i in issues)
        if has_critical:
            should_merge = False
        
        return ReviewResult(
            issues=issues,
            should_merge=should_merge,
            decline_reason=decline_reason,
            raw_response=response
        )
    
    def review(self, mr: dict, changes: list[dict]) -> ReviewResult:
        """Review the merge request using Claude."""
        changes_text = self._format_changes(changes)
        
        prompt = f"""Review this merge request and identify ALL issues.

## Merge Request Info
- **Title:** {mr.get('title', 'Unknown')}
- **Author:** {mr.get('author', {}).get('name', 'Unknown')}
- **Description:** {mr.get('description', 'No description')}

## Guidelines
{self.guidelines}

## Code Changes
{changes_text}

---

Now review the code and list all issues found. Be thorough - check for bugs, security issues, code quality, and suggest improvements.
Remember to use the exact format: [SEVERITY] file:line - description
End with VERDICT: MERGE or VERDICT: DECLINE"""

        message = self.client.messages.create(
            model=self.config.claude_model,
            max_tokens=self.config.claude_max_tokens,
            messages=[
                {"role": "user", "content": prompt}
            ]
        )
        
        response_text = message.content[0].text
        return self._parse_response(response_text)


# =============================================================================
# Code Reviewer (Main Logic)
# =============================================================================

class CodeReviewer:
    """Main code reviewer that orchestrates the review process."""
    
    def __init__(self, config: Config):
        self.config = config
        self.gitlab = GitLabClient(config)
        self.claude = ClaudeReviewer(config)
        self.logger = self._setup_logging()
    
    def _setup_logging(self) -> logging.Logger:
        """Set up logging."""
        logger = logging.getLogger('CodeReviewer')
        logger.setLevel(getattr(logging, self.config.log_level.upper()))
        
        # File handler
        fh = logging.FileHandler(self.config.log_file)
        fh.setLevel(logging.DEBUG)
        
        # Console handler
        ch = logging.StreamHandler()
        ch.setLevel(logging.INFO)
        
        # Formatter
        formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
        fh.setFormatter(formatter)
        ch.setFormatter(formatter)
        
        logger.addHandler(fh)
        logger.addHandler(ch)
        
        return logger
    
    def _build_summary(self, result: ReviewResult) -> str:
        """Build summary comment for MR."""
        lines = [
            "## Code Review",
            "",
            f"**Reviewed by:** {self.config.reviewer_name}",
            f"**Date:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            ""
        ]
        
        if not result.issues:
            lines.append("✅ **No issues found** - code looks good!")
        else:
            # Count by severity
            counts = {}
            for issue in result.issues:
                counts[issue.severity] = counts.get(issue.severity, 0) + 1
            
            lines.extend([
                "### Issues Found",
                "",
                "| Severity | Count |",
                "|----------|-------|"
            ])
            
            severity_icons = {
                "CRITICAL": "🔴 CRITICAL",
                "WARNING": "🟡 WARNING", 
                "INFO": "🔵 INFO",
                "MINOR": "⚪ MINOR"
            }
            
            for sev in ["CRITICAL", "WARNING", "INFO", "MINOR"]:
                if sev in counts:
                    lines.append(f"| {severity_icons[sev]} | {counts[sev]} |")
        
        lines.extend(["", "---"])
        
        if result.should_merge:
            lines.append("✅ **Status:** Approved for merge")
        else:
            reason = result.decline_reason or "Critical issues found"
            lines.append(f"❌ **Status:** Changes requested - {reason}")
        
        return "\n".join(lines)
    
    def review_mr(self, mr_url: str) -> dict:
        """Review a merge request and post feedback."""
        self.logger.info(f"Processing: {mr_url}")
        
        # Parse URL
        try:
            project_path, mr_iid = self.gitlab.parse_mr_url(mr_url)
        except ValueError as e:
            self.logger.error(f"Failed to parse URL: {e}")
            return {"success": False, "error": str(e)}
        
        # Get MR details
        self.logger.info("Fetching MR details...")
        try:
            mr = self.gitlab.get_mr(project_path, mr_iid)
            changes = self.gitlab.get_mr_changes(project_path, mr_iid)
        except requests.exceptions.RequestException as e:
            self.logger.error(f"Failed to fetch MR: {e}")
            return {"success": False, "error": str(e)}
        
        self.logger.info(f"MR: {mr.get('title')} by {mr.get('author', {}).get('name')}")
        self.logger.info(f"Files changed: {len(changes)}")
        
        # Review with Claude
        self.logger.info("Analyzing code with Claude...")
        try:
            result = self.claude.review(mr, changes)
        except Exception as e:
            self.logger.error(f"Claude review failed: {e}")
            return {"success": False, "error": str(e)}
        
        self.logger.info(f"Found {len(result.issues)} issues")
        
        # Post line comments
        if self.config.post_line_comments and result.issues:
            posted = 0
            for issue in result.issues:
                severity_tag = f"[{issue.severity}]"
                body = f"{severity_tag} {issue.message}"
                
                if self.gitlab.post_line_comment(
                    project_path, mr_iid, mr, issue.file, issue.line, body, changes
                ):
                    posted += 1
                    self.logger.debug(f"Posted comment on {issue.file}:{issue.line}")
            
            self.logger.info(f"Posted {posted}/{len(result.issues)} inline comments")
        
        # Post summary
        if self.config.post_summary:
            summary = self._build_summary(result)
            self.gitlab.post_comment(project_path, mr_iid, summary)
            self.logger.info("Posted summary comment")
        
        # Merge if appropriate
        action = "reviewed"
        if result.should_merge and self.config.auto_merge:
            self.logger.info("Attempting to merge...")
            if self.gitlab.merge_mr(project_path, mr_iid):
                action = "merged"
                self.logger.info("Successfully merged!")
            else:
                action = "approved (merge failed)"
                self.logger.warning("Merge failed - may require manual merge")
        elif not result.should_merge:
            action = "changes requested"
            self.logger.info("Changes requested - not merging")
        
        # Build summary for return
        issue_summary = "no issues"
        if result.issues:
            parts = []
            counts = {}
            for issue in result.issues:
                counts[issue.severity] = counts.get(issue.severity, 0) + 1
            for sev in ["CRITICAL", "WARNING", "INFO", "MINOR"]:
                if sev in counts:
                    parts.append(f"{counts[sev]} {sev.lower()}")
            issue_summary = ", ".join(parts)
        
        return {
            "success": True,
            "mr_title": mr.get('title'),
            "author": mr.get('author', {}).get('name'),
            "issues_count": len(result.issues),
            "issues_summary": issue_summary,
            "action": action,
            "should_merge": result.should_merge
        }


# =============================================================================
# CLI Entry Point
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="Claude Code Reviewer - Automated MR Reviews",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python reviewer.py https://gitlab.com/group/project/-/merge_requests/123
  python reviewer.py --config my-config.properties <MR_URL>
  python reviewer.py --no-merge <MR_URL>
        """
    )
    
    parser.add_argument(
        "mr_url",
        help="GitLab merge request URL to review"
    )
    
    parser.add_argument(
        "--config", "-c",
        default="config.properties",
        help="Path to config file (default: config.properties)"
    )
    
    parser.add_argument(
        "--no-merge",
        action="store_true",
        help="Review only, don't auto-merge even if approved"
    )
    
    parser.add_argument(
        "--no-comments",
        action="store_true", 
        help="Don't post inline comments"
    )
    
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Review but don't post any comments or merge"
    )
    
    args = parser.parse_args()
    
    # Load config
    try:
        config = Config.load(args.config)
    except FileNotFoundError as e:
        print(f"Error: {e}")
        print("Create a config.properties file or specify one with --config")
        return 1
    
    # Override config with CLI args
    if args.no_merge:
        config.auto_merge = False
    if args.no_comments:
        config.post_line_comments = False
    if args.dry_run:
        config.auto_merge = False
        config.post_line_comments = False
        config.post_summary = False
    
    # Validate config
    if not config.claude_api_key or config.claude_api_key.startswith('sk-ant-xxxxx'):
        print("Error: Please set your CLAUDE_API_KEY in config.properties")
        return 1
    
    if not config.gitlab_token or config.gitlab_token.startswith('glpat-xxxxx'):
        print("Error: Please set your GITLAB_TOKEN in config.properties")
        return 1
    
    # Run review
    reviewer = CodeReviewer(config)
    result = reviewer.review_mr(args.mr_url)
    
    if result["success"]:
        print(f"\n{'='*60}")
        print(f"Review Complete: {result['mr_title']}")
        print(f"Author: {result['author']}")
        print(f"Issues: {result['issues_summary']}")
        print(f"Action: {result['action']}")
        print(f"{'='*60}")
        return 0
    else:
        print(f"\nReview Failed: {result.get('error', 'Unknown error')}")
        return 1


if __name__ == "__main__":
    exit(main())
