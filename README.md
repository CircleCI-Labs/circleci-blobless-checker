<h1 align="center">
  <br>
  <a href="https://www.circleci.com/"><img src="./circleci-logo.png" alt="CircleCI" width="200"></a>
  <br>
  Blobless Checkout Fixer
  <br>
</h1>

<h4 align="center">Open-source to check or fix potental issues with <a href="https://circleci.com/changelog/default-method-used-to-checkout-code-from-your-repository-is-changing-on-nov/" target="_blank">blobless checkout</a>.</h4>

<p align="center">
  <a href="#introduction">Introduction</a> •
  <a href="#quick-start">Quick Start</a> •
  <a href="#whats-included">What's Included</a> •
  <a href="#minimum-requirements">Minimum Requirements</a> •
    <a href="#documentation">Documentation</a> •
  <a href="#contributing">Contributing</a>
</p>


> This repository is part of CircleCI Labs - solutions developed by CircleCI's field engineering team based on real customer needs.
> 
> ✅ **Created by Field Engineers @ CircleCI**  
> ✅ **Used by real CircleCI customers**  
> ❌ **NOT officially supported by CircleCI support**

### Note: At this time, Bitbucket and Gitlab VCS are not supported.

## Introduction

CircleCI's adoption of blobless checkout deliver fast code checkout during your job steps. This toolkit helps you quickly analyze your codebase where blobless checkouts may cause indeterminate job failures, and take actionable steps to update the checkout method to the classic "full" checkout with a ready to use script.

### What you can discover:

* What projects and jobs are likely to have a conflict
* Step by step guidance in making corrective changes

## Quick Start

```bash
git clone git@github.com:CircleCI-Labs/circleci-blobless-checker.git
cd circleci-blobless-checker

# Install GitHub CLI
brew install gh # on macOS
# Else, visit https://github.com/cli/cli#installation

# Optional but recommended, create a virtual environment
python3 -m venv <venv_name>
source <venv_name>/bin/activate # Activate the environment

# Install the requirements
pip install -r requirements_circleci_scanner.txt

# Run the script
./search_circleci_configs.py

# Stop the virtual environment when finished with the script
deactivate
```

## What's Included

* **Utility to check config.yml files across select repos** - Quickly publish finding to a separate file to make changes on now, or in the future
* **Requirements file** - Install the minimum needed dependencies to run the script

## Minimum Requirements

* Python 3.12+ (Older versions may work, but are not officially supported)
* A CircleCI personal API token ([get yours here](https://app.circleci.com/settings/user/tokens))
* An organisation ID (find this in "Organization Settings")

## Documentation

* [**Blobless Checkout Rollout**](https://circleci.com/changelog/default-method-used-to-checkout-code-from-your-repository-is-changing-on-nov/) - Changelog announcement
* [**Checkout Methods**](https://circleci.com/docs/reference/configuration-reference/#checkout) - CircleCI documentation on checkout methods

### Ways to Contribute

* Request additions
* Share real-world optimization stories
* Fix bugs or improve documentation
