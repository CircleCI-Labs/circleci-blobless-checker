#!/usr/bin/env python3
"""
Search GitHub repositories for specific keywords in CircleCI config files.

This script scans all accessible GitHub repositories for .circleci/config.yml files
and searches for keywords: sonar, sonarqube, sonarcloud, sentry, coverage, scanning.

Results are grouped by repository and written to check_for_blobless.txt

Optionally, the script can modify jobs containing these keywords to use
`method: full` for checkout instead of blobless checkout.
"""

import os
import re
import subprocess
import tempfile
import shutil
from collections import defaultdict
from pathlib import Path

import yaml


KEYWORDS = ["sonar", "sonarqube", "sonarcloud", "sentry", "coverage", "scanning"]
OUTPUT_FILE = "check_for_blobless.txt"


def get_user_organizations():
    """
    Get list of organizations the authenticated user belongs to.
    Returns a list of organization logins (names).
    """
    import json
    
    try:
        # Get the authenticated user's login
        user_result = subprocess.run(
            ["gh", "api", "user", "--jq", ".login"],
            capture_output=True,
            text=True,
            check=True
        )
        username = user_result.stdout.strip()
        
        # Get organizations the user is a member of
        org_result = subprocess.run(
            ["gh", "api", "user/orgs", "--jq", ".[].login"],
            capture_output=True,
            text=True,
            check=True
        )
        
        orgs = [org.strip() for org in org_result.stdout.strip().split("\n") if org.strip()]
        
        # Include the user's personal account as an option
        return {"username": username, "organizations": orgs}
    
    except subprocess.CalledProcessError as e:
        print(f"Error fetching organizations: {e.stderr}")
        return {"username": None, "organizations": []}
    except FileNotFoundError:
        print("Error: GitHub CLI (gh) is not installed. Please install it first.")
        print("  brew install gh  # on macOS")
        print("  Then run: gh auth login")
        return {"username": None, "organizations": []}


def prompt_org_selection(user_info):
    """
    Prompt the user to select which organization(s) to scan.
    Returns a list of selected owners (usernames/org names).
    """
    username = user_info["username"]
    orgs = user_info["organizations"]
    
    print("\n" + "=" * 50)
    print("Available accounts to scan:")
    print("=" * 50)
    
    options = []
    
    # Option 0: All
    print(f"  0. [ALL] - Scan all accounts")
    
    # Option 1: Personal account
    if username:
        print(f"  1. {username} (personal)")
        options.append(username)
    
    # Remaining options: Organizations
    for i, org in enumerate(orgs, start=2):
        print(f"  {i}. {org} (organization)")
        options.append(org)
    
    print("=" * 50)
    
    while True:
        selection = input("\nEnter your choice (comma-separated for multiple, e.g., '1,3,4'): ").strip()
        
        if not selection:
            print("No selection made. Please try again.")
            continue
        
        try:
            # Parse selection
            indices = [int(x.strip()) for x in selection.split(",")]
            
            # Check for "all" selection
            if 0 in indices:
                print(f"\nSelected: All accounts ({len(options)} total)")
                return options
            
            # Validate indices
            selected = []
            for idx in indices:
                if idx < 1 or idx > len(options):
                    print(f"Invalid selection: {idx}. Please enter numbers between 0 and {len(options)}.")
                    selected = []
                    break
                selected.append(options[idx - 1])
            
            if selected:
                print(f"\nSelected: {', '.join(selected)}")
                return selected
        
        except ValueError:
            print("Invalid input. Please enter numbers separated by commas.")


def get_github_repos(owners=None):
    """
    Get list of GitHub repositories for specified owners using gh CLI.
    
    Args:
        owners: List of owner names (usernames or org names) to fetch repos for.
                If None, fetches all accessible repos.
    
    Returns a list of dicts with 'name' and 'isArchived' keys.
    """
    import json
    
    all_repos = []
    
    try:
        if owners is None:
            # Fetch all accessible repos (original behavior)
            result = subprocess.run(
                ["gh", "repo", "list", "--limit", "1000", "--json", "nameWithOwner,isArchived"],
                capture_output=True,
                text=True,
                check=True
            )
            repos = json.loads(result.stdout)
            all_repos = [{"name": repo["nameWithOwner"], "isArchived": repo["isArchived"]} for repo in repos]
        else:
            # Fetch repos for each specified owner
            for owner in owners:
                print(f"  Fetching repos for {owner}...")
                result = subprocess.run(
                    ["gh", "repo", "list", owner, "--limit", "1000", "--json", "nameWithOwner,isArchived"],
                    capture_output=True,
                    text=True,
                    check=True
                )
                repos = json.loads(result.stdout)
                owner_repos = [{"name": repo["nameWithOwner"], "isArchived": repo["isArchived"]} for repo in repos]
                all_repos.extend(owner_repos)
                print(f"    Found {len(owner_repos)} repos")
        
        return all_repos
    
    except subprocess.CalledProcessError as e:
        print(f"Error fetching repos: {e.stderr}")
        return all_repos  # Return what we have so far
    except FileNotFoundError:
        print("Error: GitHub CLI (gh) is not installed. Please install it first.")
        print("  brew install gh  # on macOS")
        print("  Then run: gh auth login")
        return []


def check_repo_for_circleci_config(repo_info):
    """Check if a repository has a .circleci/config.yml file and return its contents."""
    repo_name = repo_info["name"]
    try:
        # Use gh api to get the file contents directly without cloning
        result = subprocess.run(
            ["gh", "api", f"repos/{repo_name}/contents/.circleci/config.yml"],
            capture_output=True,
            text=True
        )
        
        if result.returncode != 0:
            return None
        
        import json
        import base64
        
        data = json.loads(result.stdout)
        if "content" in data:
            # Content is base64 encoded
            content = base64.b64decode(data["content"]).decode("utf-8")
            return content
        return None
    except Exception as e:
        print(f"  Error checking {repo_name}: {e}")
        return None


def search_keywords_in_config(config_content):
    """
    Search for keywords in the config content.
    Returns a dict of keyword -> list of line numbers where found.
    """
    findings = defaultdict(list)
    lines = config_content.split("\n")
    
    # Create case-insensitive pattern for all keywords
    pattern = re.compile("|".join(KEYWORDS), re.IGNORECASE)
    
    for line_num, line in enumerate(lines, start=1):
        matches = pattern.findall(line)
        for match in matches:
            # Normalize to lowercase for grouping
            keyword = match.lower()
            findings[keyword].append(line_num)
    
    return findings


def find_jobs_with_keywords(config_content):
    """
    Parse the CircleCI config and find jobs that contain keywords.
    Returns a list of job names that have keyword matches.
    """
    try:
        config = yaml.safe_load(config_content)
    except yaml.YAMLError:
        return []
    
    if not config or not isinstance(config, dict):
        return []
    
    jobs = config.get("jobs", {})
    if not jobs or not isinstance(jobs, dict):
        return []
    
    pattern = re.compile("|".join(KEYWORDS), re.IGNORECASE)
    jobs_with_keywords = []
    
    for job_name, job_config in jobs.items():
        # Convert job config to string to search for keywords
        job_str = yaml.dump(job_config, default_flow_style=False)
        if pattern.search(job_str):
            jobs_with_keywords.append(job_name)
    
    return jobs_with_keywords


def find_job_line_ranges(config_content, job_names):
    """
    Find the line ranges for each job in the config.
    Returns a dict of job_name -> (start_line, end_line) (0-indexed).
    """
    lines = config_content.split('\n')
    job_ranges = {}
    
    # Find the 'jobs:' section
    jobs_section_start = None
    jobs_indent = None
    
    for i, line in enumerate(lines):
        stripped = line.lstrip()
        if stripped.startswith('jobs:'):
            jobs_section_start = i
            jobs_indent = len(line) - len(stripped)
            break
    
    if jobs_section_start is None:
        return {}
    
    # Find each job within the jobs section
    current_job = None
    current_job_start = None
    job_indent = None
    
    for i in range(jobs_section_start + 1, len(lines)):
        line = lines[i]
        
        # Skip empty lines and comments
        if not line.strip() or line.strip().startswith('#'):
            continue
        
        current_indent = len(line) - len(line.lstrip())
        
        # If we're back to jobs indent level or less, we've left the jobs section
        if current_indent <= jobs_indent and line.strip():
            if current_job and current_job in job_names:
                job_ranges[current_job] = (current_job_start, i - 1)
            break
        
        # Check if this is a job definition (one level deeper than 'jobs:')
        if job_indent is None:
            job_indent = current_indent
        
        if current_indent == job_indent:
            # Save the previous job range
            if current_job and current_job in job_names:
                job_ranges[current_job] = (current_job_start, i - 1)
            
            # Check if this line defines a job we care about
            for job_name in job_names:
                # Match "job_name:" at the start of the line (with proper indent)
                if line.strip().startswith(f'{job_name}:'):
                    current_job = job_name
                    current_job_start = i
                    break
            else:
                current_job = None
                current_job_start = None
    
    # Handle the last job
    if current_job and current_job in job_names:
        job_ranges[current_job] = (current_job_start, len(lines) - 1)
    
    return job_ranges


def add_checkout_method_full(config_content, job_names):
    """
    Modify the config to add 'method: full' to checkout steps in specified jobs.
    
    This uses surgical text editing to preserve the original formatting,
    only modifying the checkout lines themselves.
    
    Handles various checkout formats:
    - checkout (simple, as a string in steps list)
    - checkout: (with existing options)
    
    Returns the modified config content as a string, or None if no changes needed.
    """
    lines = config_content.split('\n')
    modified = False
    
    # Find line ranges for jobs we care about
    job_ranges = find_job_line_ranges(config_content, job_names)
    
    if not job_ranges:
        return None
    
    # Process each job's lines
    for job_name, (start_line, end_line) in job_ranges.items():
        i = start_line
        while i <= end_line and i < len(lines):
            line = lines[i]
            stripped = line.strip()
            
            # Pattern 1: Simple "- checkout" on its own line
            # This needs to become multi-line with method: full
            if stripped == '- checkout':
                indent = line[:len(line) - len(line.lstrip())]
                # Get the base indent for the checkout options (2 more spaces than the dash)
                step_indent = indent + '  '
                
                # Replace with checkout block
                lines[i] = f'{indent}- checkout:'
                # Insert the method line after
                lines.insert(i + 1, f'{step_indent}    method: full')
                end_line += 1  # We added a line
                modified = True
                i += 2
                continue
            
            # Pattern 2: "- checkout:" with possible existing options
            checkout_match = re.match(r'^(\s*)- checkout:\s*$', line)
            if checkout_match:
                indent = checkout_match.group(1)
                step_indent = indent + '  '
                
                # Check if there are existing options on following lines
                has_method = False
                method_line_idx = None
                next_step_idx = None
                
                # Look at following lines to find existing options or next step
                j = i + 1
                while j <= end_line and j < len(lines):
                    next_line = lines[j]
                    next_stripped = next_line.strip()
                    
                    # Skip empty lines and comments
                    if not next_stripped or next_stripped.startswith('#'):
                        j += 1
                        continue
                    
                    next_indent = len(next_line) - len(next_line.lstrip())
                    
                    # If indent is same or less than checkout line, we've hit the next step
                    if next_indent <= len(indent) + 2:
                        next_step_idx = j
                        break
                    
                    # Check if this is a method: line
                    if next_stripped.startswith('method:'):
                        has_method = True
                        method_line_idx = j
                        # Check if it's already 'full'
                        if 'full' not in next_stripped:
                            # Replace the method value
                            method_indent = next_line[:len(next_line) - len(next_line.lstrip())]
                            lines[j] = f'{method_indent}method: full'
                            modified = True
                        break
                    
                    j += 1
                
                # If no method was found, add it
                if not has_method:
                    # Insert method line right after "- checkout:"
                    option_indent = indent + '    '  # 4 spaces more than the dash
                    lines.insert(i + 1, f'{option_indent}method: full')
                    end_line += 1
                    modified = True
                
                i = j if j <= end_line else i + 1
                continue
            
            # Pattern 3: "- checkout: {}" or "- checkout: ~" (empty/null)
            empty_checkout_match = re.match(r'^(\s*)- checkout:\s*(\{\}|~|null)\s*$', line)
            if empty_checkout_match:
                indent = empty_checkout_match.group(1)
                # Replace the whole line and add method
                lines[i] = f'{indent}- checkout:'
                lines.insert(i + 1, f'{indent}    method: full')
                end_line += 1
                modified = True
                i += 2
                continue
            
            i += 1
    
    if not modified:
        return None
    
    return '\n'.join(lines)


def create_pull_request(repo_name, original_content, modified_content, job_names, branch_name="fix/checkout-method-full"):
    """
    Create a pull request with the modified config.
    
    Steps:
    1. Clone the repo (shallow)
    2. Create a new branch
    3. Update the config file
    4. Commit and push
    5. Create PR
    
    Returns True if successful, False otherwise.
    """
    import json
    
    # Check if repo is archived first
    try:
        repo_result = subprocess.run(
            ["gh", "api", f"repos/{repo_name}", "--jq", ".archived"],
            capture_output=True,
            text=True,
            check=True
        )
        if repo_result.stdout.strip() == "true":
            print(f"    [SKIP] Skipping {repo_name} - repository is archived")
            return False
    except subprocess.CalledProcessError:
        pass
    
    # Get default branch
    try:
        default_branch_result = subprocess.run(
            ["gh", "api", f"repos/{repo_name}", "--jq", ".default_branch"],
            capture_output=True,
            text=True,
            check=True
        )
        default_branch = default_branch_result.stdout.strip()
    except subprocess.CalledProcessError:
        default_branch = "main"
    
    # Create a unique branch name to avoid conflicts
    import time
    unique_branch = f"{branch_name}-{int(time.time())}"
    
    with tempfile.TemporaryDirectory() as tmpdir:
        repo_path = Path(tmpdir) / "repo"
        
        try:
            # Clone the repo (shallow clone for speed)
            print(f"    Cloning {repo_name}...")
            subprocess.run(
                ["gh", "repo", "clone", repo_name, str(repo_path), "--", "--depth", "1"],
                capture_output=True,
                text=True,
                check=True
            )
            
            # Create and checkout new branch
            subprocess.run(
                ["git", "checkout", "-b", unique_branch],
                cwd=repo_path,
                capture_output=True,
                text=True,
                check=True
            )
            
            # Write the modified config
            config_path = repo_path / ".circleci" / "config.yml"
            config_path.write_text(modified_content)
            
            # Stage the changes
            subprocess.run(
                ["git", "add", ".circleci/config.yml"],
                cwd=repo_path,
                capture_output=True,
                text=True,
                check=True
            )
            
            # Commit
            jobs_str = ", ".join(job_names)
            commit_msg = f"ci: Add checkout method: full for jobs requiring full git history\n\nJobs modified: {jobs_str}\n\nThese jobs use tools that require full git history (not blobless checkout)."
            subprocess.run(
                ["git", "commit", "-m", commit_msg],
                cwd=repo_path,
                capture_output=True,
                text=True,
                check=True
            )
            
            # Push
            print(f"    Pushing branch {unique_branch}...")
            subprocess.run(
                ["git", "push", "-u", "origin", unique_branch],
                cwd=repo_path,
                capture_output=True,
                text=True,
                check=True
            )
            
            # Create PR
            print(f"    Creating pull request...")
            pr_title = "ci: Use full checkout for jobs requiring complete git history"
            pr_body = f"""## Summary
This PR modifies the CircleCI configuration to use `method: full` for checkout in jobs that require complete git history.

## Jobs Modified
{chr(10).join(f'- `{job}`' for job in job_names)}

## Why This Change?
Some tools (like SonarQube, Sentry, coverage tools) require access to the full git history to function correctly. The default blobless checkout may not provide sufficient git history for these tools.

Adding `method: full` ensures the checkout step retrieves the complete repository history.

## Changes
- Added `method: full` to checkout steps in the affected jobs

---
*This PR was automatically generated by the CircleCI config scanner.*
"""
            
            pr_result = subprocess.run(
                ["gh", "pr", "create",
                 "--repo", repo_name,
                 "--title", pr_title,
                 "--body", pr_body,
                 "--base", default_branch,
                 "--head", unique_branch],
                cwd=repo_path,
                capture_output=True,
                text=True
            )
            
            if pr_result.returncode == 0:
                pr_url = pr_result.stdout.strip()
                print(f"    [OK] PR created: {pr_url}")
                return True
            else:
                print(f"    [ERROR] Failed to create PR: {pr_result.stderr}")
                return False
            
        except subprocess.CalledProcessError as e:
            print(f"    [ERROR] {e.stderr if e.stderr else str(e)}")
            return False
        except Exception as e:
            print(f"    [ERROR] {e}")
            return False


def display_job_diff(repo_name, original_content, modified_content, job_names):
    """Display a preview of the changes for a specific repo."""
    print(f"\n{'=' * 70}")
    print(f"Repository: {repo_name}")
    print(f"Jobs to modify: {', '.join(job_names)}")
    print(f"{'=' * 70}")
    
    # Show a simple diff-like preview
    original_lines = original_content.split('\n')
    modified_lines = modified_content.split('\n')
    
    # Find checkout-related lines to show context
    for job_name in job_names:
        print(f"\n  Job: {job_name}")
        print(f"  Change: checkout → checkout with method: full")
    
    print()


def prompt_modification_action(results, configs):
    """
    Prompt user for how to handle modifications.
    
    Options:
    1. Modify all jobs in all repos (create PRs)
    2. Review each repo one by one
    3. Exit and review the text file manually
    
    Returns the user's choice.
    """
    # Filter to only active (non-archived) repos
    active_repos = {
        repo: data for repo, data in results.items() 
        if not data["isArchived"]
    }
    
    if not active_repos:
        print("\n[WARNING] No active (non-archived) repositories with keyword matches found.")
        print("   Archived repositories cannot be modified.")
        return "exit"
    
    total_jobs = sum(
        len(configs[repo]["jobs_with_keywords"]) 
        for repo in active_repos 
        if repo in configs and configs[repo].get("jobs_with_keywords")
    )
    
    print("\n" + "=" * 70)
    print("MODIFICATION OPTIONS")
    print("=" * 70)
    print(f"\nFound {len(active_repos)} active repositories with keyword matches.")
    print(f"Total jobs that can be modified: {total_jobs}")
    print("\nWhat would you like to do?\n")
    print("  1. Modify ALL - Create PRs for all repositories at once")
    print("  2. Review ONE BY ONE - Review each repository and decide individually")
    print("  3. EXIT - Review the results file manually (no changes made)")
    print()
    
    while True:
        choice = input("Enter your choice (1/2/3): ").strip()
        if choice in ["1", "2", "3"]:
            return {"1": "all", "2": "review", "3": "exit"}[choice]
        print("Invalid choice. Please enter 1, 2, or 3.")


def process_all_repos(results, configs):
    """Create PRs for all active repos with keyword matches."""
    active_repos = {
        repo: data for repo, data in results.items() 
        if not data["isArchived"] and repo in configs and configs[repo].get("modified_content")
    }
    
    print(f"\nCreating PRs for {len(active_repos)} repositories...\n")
    
    success_count = 0
    for repo_name, repo_data in active_repos.items():
        config_data = configs[repo_name]
        print(f"\nProcessing {repo_name}...")
        
        success = create_pull_request(
            repo_name,
            config_data["original_content"],
            config_data["modified_content"],
            config_data["jobs_with_keywords"]
        )
        if success:
            success_count += 1
    
    print(f"\n[DONE] Created {success_count}/{len(active_repos)} pull requests.")


def process_repos_one_by_one(results, configs):
    """Review and process each repo individually."""
    active_repos = {
        repo: data for repo, data in results.items() 
        if not data["isArchived"] and repo in configs and configs[repo].get("modified_content")
    }
    
    print(f"\nReviewing {len(active_repos)} repositories one by one...\n")
    
    success_count = 0
    skipped_count = 0
    
    for i, (repo_name, repo_data) in enumerate(active_repos.items(), 1):
        config_data = configs[repo_name]
        
        display_job_diff(
            repo_name,
            config_data["original_content"],
            config_data["modified_content"],
            config_data["jobs_with_keywords"]
        )
        
        print(f"[{i}/{len(active_repos)}] Create PR for this repository?")
        print("  y = Yes, create PR")
        print("  n = No, skip this repo")
        print("  q = Quit (stop reviewing)")
        
        while True:
            choice = input("\nYour choice (y/n/q): ").strip().lower()
            if choice in ["y", "n", "q"]:
                break
            print("Invalid choice. Please enter y, n, or q.")
        
        if choice == "q":
            print("\nStopping review.")
            break
        elif choice == "n":
            print("  Skipped")
            skipped_count += 1
        else:  # choice == "y"
            success = create_pull_request(
                repo_name,
                config_data["original_content"],
                config_data["modified_content"],
                config_data["jobs_with_keywords"]
            )
            if success:
                success_count += 1
    
    print(f"\n[DONE] Created {success_count} pull requests, skipped {skipped_count}.")


def parse_results_file():
    """
    Parse the existing results file to extract repository information.
    Returns a list of repo names and their status (active/archived).
    """
    if not os.path.exists(OUTPUT_FILE):
        return None
    
    repos = []
    current_repo = None
    current_status = None
    current_jobs = []
    
    try:
        with open(OUTPUT_FILE, "r") as f:
            content = f.read()
        
        # Check if file has content
        if "No matches found" in content:
            return []
        
        lines = content.split('\n')
        for line in lines:
            # Match repository lines like "Repository: owner/repo [ACTIVE]"
            if line.startswith("Repository: "):
                # Save previous repo if exists
                if current_repo:
                    repos.append({
                        "name": current_repo,
                        "isArchived": current_status == "ARCHIVED",
                        "jobs": current_jobs
                    })
                
                # Parse new repo
                parts = line[len("Repository: "):].strip()
                if "[ARCHIVED]" in parts:
                    current_repo = parts.replace("[ARCHIVED]", "").strip()
                    current_status = "ARCHIVED"
                elif "[ACTIVE]" in parts:
                    current_repo = parts.replace("[ACTIVE]", "").strip()
                    current_status = "ACTIVE"
                else:
                    current_repo = parts.strip()
                    current_status = "ACTIVE"
                current_jobs = []
            
            # Match jobs line
            elif line.strip().startswith("Jobs with keywords:"):
                jobs_str = line.split(":", 1)[1].strip()
                current_jobs = [j.strip() for j in jobs_str.split(",") if j.strip()]
        
        # Don't forget the last repo
        if current_repo:
            repos.append({
                "name": current_repo,
                "isArchived": current_status == "ARCHIVED",
                "jobs": current_jobs
            })
        
        return repos
    
    except Exception as e:
        print(f"Error parsing results file: {e}")
        return None


def load_repos_from_results():
    """
    Load repository data from the results file and fetch their configs.
    Returns results and configs dicts ready for modification.
    """
    parsed_repos = parse_results_file()
    
    if parsed_repos is None:
        print(f"\n[ERROR] Could not find or parse {OUTPUT_FILE}")
        return None, None
    
    if not parsed_repos:
        print(f"\n[INFO] No repositories with matches found in {OUTPUT_FILE}")
        return None, None
    
    print(f"\nFound {len(parsed_repos)} repositories in {OUTPUT_FILE}")
    
    # Filter to only active repos with jobs
    active_repos = [r for r in parsed_repos if not r["isArchived"] and r.get("jobs")]
    
    if not active_repos:
        print("\n[INFO] No active repositories with modifiable jobs found.")
        return None, None
    
    print(f"Loading configs for {len(active_repos)} active repositories with jobs...\n")
    
    results = {}
    configs = {}
    
    for i, repo_info in enumerate(active_repos, start=1):
        repo_name = repo_info["name"]
        jobs = repo_info["jobs"]
        
        print(f"[{i}/{len(active_repos)}] Fetching {repo_name}...", end=" ")
        
        # Fetch the config content
        config_content = check_repo_for_circleci_config({"name": repo_name})
        
        if config_content is None:
            print("Could not fetch config")
            continue
        
        # Re-verify jobs with keywords (in case config changed)
        jobs_with_keywords = find_jobs_with_keywords(config_content)
        
        if not jobs_with_keywords:
            print("No jobs with keywords found (config may have changed)")
            continue
        
        # Prepare modification
        modified_content = add_checkout_method_full(config_content, jobs_with_keywords)
        
        if modified_content:
            results[repo_name] = {"findings": {}, "isArchived": False}
            configs[repo_name] = {
                "original_content": config_content,
                "modified_content": modified_content,
                "jobs_with_keywords": jobs_with_keywords
            }
            print(f"Ready ({len(jobs_with_keywords)} jobs)")
        else:
            print("Already has method: full or no checkout steps")
    
    return results, configs


def prompt_initial_action():
    """
    Prompt user to choose between scanning repos or loading previous results.
    """
    has_results_file = os.path.exists(OUTPUT_FILE)
    
    print("\n" + "=" * 70)
    print("What would you like to do?")
    print("=" * 70)
    print("\n  1. SCAN - Scan repositories for keywords (full scan)")
    
    if has_results_file:
        print(f"  2. LOAD - Load previous results from {OUTPUT_FILE} and modify")
    else:
        print(f"  2. LOAD - (not available, {OUTPUT_FILE} not found)")
    
    print("  3. EXIT - Exit the script")
    print()
    
    while True:
        choice = input("Enter your choice (1/2/3): ").strip()
        
        if choice == "1":
            return "scan"
        elif choice == "2":
            if has_results_file:
                return "load"
            else:
                print(f"[ERROR] {OUTPUT_FILE} not found. Please run a scan first.")
        elif choice == "3":
            return "exit"
        else:
            print("Invalid choice. Please enter 1, 2, or 3.")


def prompt_continue_after_interrupt(scanned_count, total_count, results_count):
    """
    Prompt user after they interrupt the scan.
    Returns 'continue' to proceed with results, 'exit' to quit.
    """
    print(f"\n\n" + "=" * 70)
    print("SCAN INTERRUPTED")
    print("=" * 70)
    print(f"\nScanned {scanned_count} of {total_count} repositories.")
    print(f"Found {results_count} repositories with keyword matches so far.")
    
    if results_count == 0:
        print("\nNo matches found yet. Nothing to review.")
        return "exit"
    
    print("\nWhat would you like to do?\n")
    print("  1. CONTINUE - Proceed with the results found so far")
    print("  2. EXIT - Exit without reviewing results")
    print()
    
    while True:
        choice = input("Enter your choice (1/2): ").strip()
        if choice == "1":
            return "continue"
        elif choice == "2":
            return "exit"
        else:
            print("Invalid choice. Please enter 1 or 2.")


def scan_repositories():
    """
    Perform a full scan of repositories for keywords.
    Returns results and configs dicts.
    User can press Ctrl+C to stop scanning and proceed with results found so far.
    """
    print("\nDetecting GitHub organizations...\n")
    
    # Get user info and organizations
    user_info = get_user_organizations()
    
    if not user_info["username"] and not user_info["organizations"]:
        print("Unable to detect user or organizations. Please ensure you are logged in with 'gh auth login'.")
        return None, None
    
    # Prompt user to select organizations
    selected_owners = prompt_org_selection(user_info)
    
    if not selected_owners:
        print("No accounts selected. Exiting.")
        return None, None
    
    print(f"\nFetching repositories for selected accounts...")
    repos = get_github_repos(selected_owners)
    
    if not repos:
        print("No repositories found or unable to fetch repositories.")
        return None, None
    
    print(f"\nFound {len(repos)} repositories. Scanning for .circleci/config.yml files...")
    print("(Press Ctrl+C at any time to stop and review results so far)\n")
    
    results = {}  # repo_name -> {"findings": {keyword -> [line_numbers]}, "isArchived": bool}
    configs = {}  # repo_name -> {"original_content": str, "modified_content": str, "jobs_with_keywords": list}
    
    scan_interrupted = False
    scanned_count = 0
    
    try:
        for i, repo_info in enumerate(repos, start=1):
            scanned_count = i
            repo_name = repo_info["name"]
            is_archived = repo_info["isArchived"]
            archive_label = " [ARCHIVED]" if is_archived else ""
            
            print(f"[{i}/{len(repos)}] Checking {repo_name}{archive_label}...", end=" ", flush=True)
            
            config_content = check_repo_for_circleci_config(repo_info)
            
            if config_content is None:
                print("No CircleCI config found")
                continue
            
            findings = search_keywords_in_config(config_content)
            
            if findings:
                results[repo_name] = {"findings": findings, "isArchived": is_archived}
                keyword_count = sum(len(lines) for lines in findings.values())
                print(f"Found {keyword_count} keyword matches!")
                
                # Find jobs with keywords and prepare modifications
                jobs_with_keywords = find_jobs_with_keywords(config_content)
                if jobs_with_keywords:
                    modified_content = add_checkout_method_full(config_content, jobs_with_keywords)
                    configs[repo_name] = {
                        "original_content": config_content,
                        "modified_content": modified_content,
                        "jobs_with_keywords": jobs_with_keywords
                    }
            else:
                print("CircleCI config found, no keywords matched")
    
    except KeyboardInterrupt:
        scan_interrupted = True
        action = prompt_continue_after_interrupt(scanned_count, len(repos), len(results))
        if action == "exit":
            print("\nExiting.")
            return None, None
        print("\nContinuing with partial results...")
    
    # Write results to output file
    print(f"\nWriting results to {OUTPUT_FILE}...")
    
    # Count archived vs active repos with matches
    archived_count = sum(1 for r in results.values() if r["isArchived"])
    active_count = len(results) - archived_count
    
    with open(OUTPUT_FILE, "w") as f:
        f.write("=" * 70 + "\n")
        f.write("CircleCI Config Keyword Search Results\n")
        if scan_interrupted:
            f.write(f"[PARTIAL SCAN - interrupted after {scanned_count}/{len(repos)} repos]\n")
        f.write(f"Accounts scanned: {', '.join(selected_owners)}\n")
        f.write(f"Keywords searched: {', '.join(KEYWORDS)}\n")
        f.write(f"Repositories scanned: {scanned_count} of {len(repos)}\n")
        f.write(f"Repositories with matches: {len(results)}\n")
        f.write(f"  - Active: {active_count}\n")
        f.write(f"  - Archived: {archived_count}\n")
        f.write("=" * 70 + "\n\n")
        
        if not results:
            f.write("No matches found in any repository.\n")
        else:
            # Sort repos: active first, then archived, alphabetically within each group
            sorted_repos = sorted(
                results.keys(),
                key=lambda r: (results[r]["isArchived"], r.lower())
            )
            
            for repo_name in sorted_repos:
                repo_data = results[repo_name]
                findings = repo_data["findings"]
                is_archived = repo_data["isArchived"]
                
                status = "[ARCHIVED]" if is_archived else "[ACTIVE]"
                
                f.write("-" * 70 + "\n")
                f.write(f"Repository: {repo_name} {status}\n")
                f.write("-" * 70 + "\n")
                
                for keyword in sorted(findings.keys()):
                    line_numbers = findings[keyword]
                    lines_str = ", ".join(str(ln) for ln in sorted(line_numbers))
                    f.write(f"  {keyword}: lines {lines_str}\n")
                
                # Add jobs info if available
                if repo_name in configs and configs[repo_name].get("jobs_with_keywords"):
                    jobs = configs[repo_name]["jobs_with_keywords"]
                    f.write(f"  Jobs with keywords: {', '.join(jobs)}\n")
                
                f.write("\n")
    
    if scan_interrupted:
        print(f"Partial scan complete! Results written to {OUTPUT_FILE}")
        print(f"Scanned {scanned_count} of {len(repos)} repositories.")
    else:
        print(f"Done! Results written to {OUTPUT_FILE}")
    print(f"Found keywords in {len(results)} repositories.")
    
    return results, configs


def main():
    print("=" * 70)
    print("CircleCI Config Scanner - Keyword Search & Checkout Modifier")
    print("=" * 70)
    
    # Initial action selection
    initial_action = prompt_initial_action()
    
    if initial_action == "exit":
        print("\nExiting.")
        return
    
    results = None
    configs = None
    
    if initial_action == "scan":
        results, configs = scan_repositories()
    elif initial_action == "load":
        results, configs = load_repos_from_results()
    
    if results is None or configs is None:
        return
    
    # Check if there are any modifiable configs
    modifiable_configs = {
        repo: data for repo, data in configs.items()
        if data.get("modified_content") and not results[repo]["isArchived"]
    }
    
    if not modifiable_configs:
        print("\nNo jobs found that can be modified with checkout method: full")
        return
    
    # Prompt user for modification action
    action = prompt_modification_action(results, configs)
    
    if action == "exit":
        print(f"\nExiting. Review the results in {OUTPUT_FILE}")
        return
    elif action == "all":
        process_all_repos(results, configs)
    elif action == "review":
        process_repos_one_by_one(results, configs)


if __name__ == "__main__":
    main()
