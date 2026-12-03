# GitHub Actions Self-hosted Runners

## Overview

Device Test Runner uses self-hosted GitHub Actions runners to execute workstation-dependent validation on controlled Linux and macOS environments.

Self-hosted execution is separated from normal pull-request CI.

```text
Pull Request
    ↓
GitHub-hosted CI
    ↓
PR Quality Gate
    ↓
main
    ↓
Self-hosted Validation
    ├── Linux Workstation
    └── macOS Workstation
```

## Runner Responsibilities

A self-hosted runner provides the execution host.

The runner is responsible for:

```text
Receiving GitHub Actions jobs
Providing operating-system capabilities
Providing workstation-specific tools and devices
Maintaining connectivity with GitHub Actions
```

Device Test Runner remains responsible for test orchestration, lifecycle management, timeout handling, cancellation, artifacts, and finalization.

## Runner Labels

Runner labels should represent capabilities rather than individual machine names.

Example Linux workstation:

```text
self-hosted
linux
x64
dtr-workstation
```

Example Android workstation:

```text
self-hosted
linux
x64
dtr-workstation
android
adb
```

Example macOS workstation:

```text
self-hosted
macOS
ARM64
dtr-workstation
```

Workflow jobs should request only the capabilities they require.

## Environment Validation

Every workstation job validates the execution environment before running Device Test Runner tests.

Validation includes:

```text
Operating system
Architecture
Required host commands
Python availability
Filesystem
Disk availability
Repository workspace
Platform-specific capabilities when required
```

Environment validation reports problems and fails the job.

It should not silently install or repair workstation dependencies.

Provisioning and validation are separate responsibilities.

## Project Environment

Project dependencies should remain workflow-controlled where practical.

For example:

```text
actions/setup-python
Python version
Poetry
poetry install
```

This reduces dependence on mutable globally installed workstation packages.

## Job Isolation

Self-hosted runners are persistent machines.

Unlike GitHub-hosted runners, a workstation may retain state between jobs.

Possible persistent state includes:

```text
Processes
Files
Temporary directories
Device state
Ports
Caches
Locks
Emulators
```

Device Test Runner cleanup and safe finalization are therefore important parts of self-hosted execution.

## Validation and Execution

Physical environment validation and Device Test Runner execution should normally run in the same GitHub Actions job.

Separate jobs may be scheduled onto different runners.

```text
Incorrect:

Validation Job
    ↓
Runner A

Execution Job
    ↓
Runner B
```

A successful validation of Runner A does not prove that Runner B has the same environment.

## Timeouts

GitHub Actions job timeouts provide an outer safety boundary.

Device Test Runner retains its own execution-level timeout and cancellation handling.

```text
GitHub job timeout
    ↓
Outer infrastructure boundary

Device Test Runner timeout
    ↓
Execution lifecycle boundary
```

The outer timeout is not a replacement for Device Test Runner cleanup and finalization.

## Artifacts

Self-hosted executions should upload important execution evidence back to GitHub Actions.

Artifact names should include execution identity where appropriate.

Example:

```text
dtr-linux-<github-run-id>-<attempt>
dtr-macos-<github-run-id>-<attempt>
```

This prevents workstation-local state from being the only source of diagnostic information.

## Security

Self-hosted runners execute workflow code on persistent infrastructure.

They should not execute untrusted pull-request code.

Normal pull-request validation should use GitHub-hosted runners.

Self-hosted workflows should run only from trusted source contexts such as:

```text
Protected main branch
Manual workflow dispatch
Controlled release workflows
```

Production runners should use dedicated machines or dedicated accounts where practical and should operate with minimum required privileges.

## Workstation Architecture

The recommended responsibility model is:

```text
Provisioning
    ↓
Environment / platform tooling

Scheduling
    ↓
GitHub Actions runner labels

Environment Validation
    ↓
Workstation capability checks

Execution
    ↓
Device Test Runner

Artifacts
    ↓
GitHub Actions + DTR execution evidence
```

This separation allows workstation provisioning, scheduling, validation, and test execution to evolve independently.
