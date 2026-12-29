import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import List

from runner.artifact import ArtifactManager
from runner.artifact_validator import ArtifactValidator
from runner.cancellation import CancellationReason, CancellationToken
from runner.cleanup import CleanupScope
from runner.executor import SubprocessExecutor
from runner.failure import FailureClassifier
from runner.finalization import raise_failures
from runner.manifest import (
    _canonical,
    build_manifest,
    save_manifest,
)
from runner.models import (
    ArtifactValidationResult,
    ArtifactValidationRule,
    CleanupSummary,
    ExecutionSummary,
    FailureType,
    LifecycleStepContent,
    LifecycleSteps,
    RunMetadata,
    RunnerConfig,
    RunResult,
    StepAttemptResult,
    StepResult,
)
from runner.provenance import collect_provenance
from runner.reporter import JsonReporter
from runner.retry import RetryPolicy
from runner.run_status import calculate_run_status
from runner.run_timeout import RunTimeoutWatchdog
from runner.secret_management import (
    ACTIVE_SECRETS,
    SecretProvider,
    assert_secret_source_not_interpolated,
    assert_secret_values_absent,
    resolve_secrets,
    sanitize_errors,
)
from runner.variables import StaticVariableResolver


class DeviceTestRunner:
    VERSION = "1.7.7"

    def __init__(
        self,
        executor: SubprocessExecutor,
        artifact_manager: ArtifactManager,
        artifact_validator: ArtifactValidator,
        failure_classifier: FailureClassifier,
        reporter: JsonReporter,
        show_console_output: bool = True,
        secret_providers: dict[str, SecretProvider] | None = None,
    ):
        self.executor = executor
        self.artifact_manager = artifact_manager
        self.artifact_validator = artifact_validator
        self.failure_classifier = failure_classifier
        self.reporter = reporter

        self.show_console_output = show_console_output
        self.secret_providers = secret_providers

    def run(
        self,
        config: RunnerConfig,
        cancellation_token: CancellationToken | None = None,
    ) -> RunResult:

        # Fail closed, without artifacts, subprocesses or provenance on missing secret.
        assert_secret_source_not_interpolated(config, config.secrets)

        lease = resolve_secrets(config.secrets, self.secret_providers)

        assert_secret_values_absent(config, lease)

        token = ACTIVE_SECRETS.set(lease)

        try:

            return self._run_with_secret_context(config, cancellation_token)

        finally:

            ACTIVE_SECRETS.reset(token)

    def _run_with_secret_context(
        self,
        config: RunnerConfig,
        cancellation_token: CancellationToken | None = None,
    ) -> RunResult:

        if cancellation_token is None:
            cancellation_token = CancellationToken()

        original_config = config

        # Resolve device identity before creating artifacts or starting a process.
        # One resolver snapshot is reused throughout the run.
        resolver = StaticVariableResolver(
            config.variables,
            Path.cwd(),
        )

        config = replace(
            config,
            device=resolver.resolve_dataclass(config.device, path="device"),
        )

        # DeviceInfo is resolved first (env.* / vars.*), then becomes
        # immutable runtime context for lifecycle commands and artifacts.
        resolver.bind_device(config.device)

        lease = ACTIVE_SECRETS.get()
        if lease is not None:
            assert_secret_values_absent(config, lease)

        # Snapshot source/tool dependencies before creating any run directory.
        # Untracked output paths must not contaminate Git working-tree dirty.
        provenance_snapshot = collect_provenance(
            config.provenance,
            base_dir=Path.cwd(),
        )

        if lease is not None:
            # An upstream collector might accidentally normalize a secret into
            # an observable field. Never persist its content-derived digest.

            if lease.redactor.intervals(_canonical(provenance_snapshot).decode("utf-8")):
                provenance_snapshot = lease.redactor.tree(provenance_snapshot)
                provenance_snapshot["dependency_fingerprint"] = None
                provenance_snapshot["complete"] = False
                provenance_snapshot["status"] = "PARTIAL"

        started_at = datetime.now(timezone.utc)

        started_counter = time.perf_counter()

        run_dir = self.artifact_manager.create_run_directory(
            test_case_id=config.test_case.id,
        )

        # Keep the same environment snapshot; only run.dir becomes available now.
        resolver.run_dir = str(Path(run_dir).resolve())

        config = replace(
            config,
            lifecycle=resolver.resolve_dataclass(
                config.lifecycle,
                path="lifecycle",
            ),
            artifact=replace(
                config.artifact,
                validation=resolver.resolve_dataclass(
                    config.artifact.validation,
                    path="artifact.validation",
                ),
            ),
        )

        # Snapshot fully resolved settings before starting subprocesses.
        manifest = build_manifest(
            original_config=original_config,
            resolved_config=config,
            environment=resolver.environ,
            run_dir=run_dir,
            runner_version=self.VERSION,
        )

        # The dependency snapshot is fixed before the PREPARED persistence gate.
        manifest["provenance"] = provenance_snapshot

        lease = ACTIVE_SECRETS.get()

        if lease is not None:
            manifest["secret_management"] = {
                "policy_version": 1,
                "fingerprint_policy": "secret_values_excluded",
                "managed_text_outputs": "redact_before_persistence",
                "external_artifacts": "not_scanned",
                "declarations": list(lease.metadata),
            }

            manifest = lease.redactor.tree(manifest)

        save_manifest(manifest, run_dir)

        step_results: List[StepResult] = []

        artifact_results: List[ArtifactValidationResult] = []

        run_watchdog = None

        errors: list[tuple[str, BaseException]] = []

        global_setup_success = False

        setup_success = False

        try:

            if config.run_timeout_seconds is not None:

                run_watchdog = RunTimeoutWatchdog(
                    timeout_seconds=config.run_timeout_seconds,
                    cancellation_token=cancellation_token,
                )

                run_watchdog.start()

            #
            # NORMAL LIFECYCLE
            #
            if not cancellation_token.is_cancelled:

                global_setup_success = self._run_stage(
                    stage="global_setup",
                    steps=config.lifecycle.global_setup.steps,
                    config=config,
                    run_dir=run_dir,
                    step_results=step_results,
                    stop_on_failure=True,
                    cancellation_token=cancellation_token,
                )

            if global_setup_success and not cancellation_token.is_cancelled:

                setup_success = self._run_stage(
                    stage="setup",
                    steps=config.lifecycle.setup.steps,
                    config=config,
                    run_dir=run_dir,
                    step_results=step_results,
                    stop_on_failure=True,
                    cancellation_token=cancellation_token,
                )

                if setup_success and not cancellation_token.is_cancelled:

                    self._run_stage(
                        stage="scenario",
                        steps=config.lifecycle.scenario.steps,
                        config=config,
                        run_dir=run_dir,
                        step_results=step_results,
                        stop_on_failure=True,
                        cancellation_token=cancellation_token,
                    )

        except BaseException as exc:
            errors.append(("execution", exc))

        finally:

            if run_watchdog is not None:
                try:

                    run_watchdog.stop()

                except BaseException as exc:
                    errors.append(("watchdog_stop", exc))

            try:
                #
                # CLEANUP SCOPE
                #

                cleanup_summary = self._run_cleanup(
                    config=config,
                    run_dir=run_dir,
                    step_results=step_results,
                    run_setup_completed=global_setup_success,
                )
            except BaseException as exc:
                errors.append(("cleanup", exc))

        if not errors:
            try:
                #
                # PARTIAL ARTIFACT VALIDATION
                #
                artifact_results = self.artifact_validator.validate_all(
                    rules=config.artifact.validation.rules,
                    base_dir=run_dir,
                )

                finished_at = datetime.now(timezone.utc)

                duration_seconds = time.perf_counter() - started_counter

                run_result = self._build_run_result(
                    config=config,
                    run_dir=run_dir,
                    step_results=step_results,
                    artifact_results=artifact_results,
                    cleanup_summary=cleanup_summary,
                    started_at=started_at,
                    finished_at=finished_at,
                    duration_seconds=duration_seconds,
                    cancellation_token=cancellation_token,
                )

                self.reporter.save(
                    result=run_result,
                    output_dir=str(run_dir),
                )

            except BaseException as exc:
                errors.append(("result_finalization", exc))

        if not errors:
            try:
                # Final status is updated only after result.json has been saved.
                manifest["status"] = "COMPLETED"
                manifest["result_status"] = str(run_result.summary.status)
                manifest["finished_at"] = finished_at.isoformat()
                save_manifest(manifest, run_dir)

                return run_result
            except BaseException as exc:
                errors.append(("manifest_completion", exc))

        # Persist only phase/type, never arbitrary exception messages (may contain secrets).
        try:

            manifest["status"] = "FAILED"
            manifest["finished_at"] = datetime.now(timezone.utc).isoformat()
            manifest["errors"] = [
                {"phase": phase, "type": type(exc).__name__} for phase, exc in errors
            ]
            save_manifest(manifest, run_dir)

        except BaseException as exc:
            errors.append(("manifest_failure", exc))

        sanitize_errors(errors, lease)
        raise_failures(errors)

    def _run_stage(
        self,
        stage: str,
        steps: List[LifecycleSteps],
        config: RunnerConfig,
        run_dir: Path,
        step_results: List[StepResult],
        stop_on_failure: bool,
        cancellation_token: CancellationToken,
    ) -> bool:

        stage_success = True
        retry_policy = RetryPolicy(config=config.retry)

        for step in steps:

            if cancellation_token.is_cancelled:
                return False

            step_result = self._run_step_with_retry(
                stage=stage,
                step=step,
                config=config,
                retry_policy=retry_policy,
                run_dir=run_dir,
                cancellation_token=cancellation_token,
            )

            step_results.append(step_result)

            if step_result.cancelled:
                stage_success = False
                break

            if not step_result.success:
                stage_success = False

                if stop_on_failure:
                    break

        return stage_success

    def _run_step_with_retry(
        self,
        stage: str,
        step: LifecycleStepContent,
        config: RunnerConfig,
        retry_policy: RetryPolicy,
        run_dir: Path,
        cancellation_token: CancellationToken,
    ) -> StepResult:

        attempt_results: List[StepAttemptResult] = []

        #
        # 找出這個 step 跑完後需要驗證的 Artifact Rules。
        #
        artifact_rules = self._get_rules_for_step(step_name=step.name, config=config)

        step_started_at = time.perf_counter()

        step_success = False

        step_cancelled = False

        #
        # 一個 Step 最多執行 max_attempts 次。
        #
        for attempt in range(1, config.retry.max_attempts + 1):

            #
            # ---------------------------------------------------------
            # 1. Attempt 開始前先檢查 Cancellation
            # ---------------------------------------------------------
            #
            # Normal lifecycle:
            #
            #   cancel → 不要再啟動新的 attempt
            #
            # Cleanup lifecycle:
            #
            #   teardown/global_teardown
            #
            if cancellation_token.is_cancelled:
                step_cancelled = True
                break

            #
            # ---------------------------------------------------------
            # 2. 為這一次 Attempt 建立獨立 log
            # ---------------------------------------------------------
            #
            log_writer = self.artifact_manager.create_step_log_writer(
                run_dir=run_dir,
                stage=stage,
                step_name=step.name,
                attempt=attempt,
                show_console=self.show_console_output,
            )

            #
            # ---------------------------------------------------------
            # 3. 執行 Process
            # ---------------------------------------------------------
            #
            # Executor 的責任：
            #
            # - start subprocess
            # - stdout/stderr streaming
            # - timeout
            # - cancellation
            # - terminate process tree
            # - wait until process cleanup finished
            #
            # Runner 不直接碰 PID / process group。
            #
            with log_writer:
                process_result = self.executor.execute(
                    step=step,
                    stage=stage,
                    attempt=attempt,
                    log_writer=log_writer,
                    working_directory=run_dir,
                    cancellation_token=cancellation_token,
                )

            artifact_results: List[ArtifactValidationResult] = []
            #
            # ---------------------------------------------------------
            # 4. 如果 Process 被 Cancel
            # ---------------------------------------------------------
            #
            # Cancelled:
            #
            # - 不做 artifact validation
            # - 不 retry
            # - Step = CANCELLED
            #
            if process_result.cancelled:
                attempt_results.append(process_result)
                step_cancelled = True
                break

            #
            # ---------------------------------------------------------
            # 5. Process PASS 才做 Attempt-level Artifact Validation
            # ---------------------------------------------------------
            #

            # 只有 process 成功時，
            # artifact validation 才有意義。
            if process_result.success and artifact_rules:
                artifact_results = self.artifact_validator.validate_all(
                    rules=artifact_rules, base_dir=run_dir
                )

            #
            # ---------------------------------------------------------
            # 6. 只讓 required Artifact 影響 Attempt Success
            # ---------------------------------------------------------
            #
            # optional artifact:
            #
            # validation FAIL
            # → report 留著
            # → 但不影響 step success
            #
            required_artifact_results = self._get_required_artifact_results(
                artifact_results,
            )

            #
            # ---------------------------------------------------------
            # 7. Artifact Failure Classification
            # ---------------------------------------------------------
            #
            artifact_failure_type = self.failure_classifier.classify_artifact_failure(
                artifact_results=required_artifact_results
            )

            #
            # ---------------------------------------------------------
            # 8. 決定這次 Attempt 的最終 FailureType
            # ---------------------------------------------------------
            #
            # Priority:
            #
            # Process Failure
            #     >
            # Artifact Failure
            #     >
            # NONE
            #
            if not process_result.success:
                final_failure_type = process_result.failure_type
            elif artifact_failure_type != FailureType.NONE:
                final_failure_type = artifact_failure_type
            else:
                final_failure_type = FailureType.NONE

            #
            # ---------------------------------------------------------
            # 9. Attempt Success
            # ---------------------------------------------------------
            #
            attempt_success = final_failure_type == FailureType.NONE

            #
            # ---------------------------------------------------------
            # 10. 建立完整 Attempt Result
            # ---------------------------------------------------------
            #
            attempt_result = StepAttemptResult(
                attempt=attempt,
                success=attempt_success,
                timed_out=process_result.timed_out,
                cancelled=False,
                failure_type=(final_failure_type),
                exit_code=process_result.exit_code,
                duration_seconds=process_result.duration_seconds,
                stdout=process_result.stdout,
                stderr=process_result.stderr,
                stdout_log_path=process_result.stdout_log_path,
                stderr_log_path=process_result.stderr_log_path,
                error=process_result.error,
                artifact_validation_results=artifact_results,
            )

            attempt_results.append(attempt_result)

            #
            # ---------------------------------------------------------
            # 11. PASS → Step 完成
            # ---------------------------------------------------------
            #
            if attempt_success:
                step_success = True
                break

            #
            # ---------------------------------------------------------
            # 12. 再次檢查 Cancellation
            # ---------------------------------------------------------
            #
            # 有可能 process 剛結束，
            # 但使用者這時候按下 cancel。
            #

            if cancellation_token.is_cancelled:
                step_cancelled = True
                break

            #
            # ---------------------------------------------------------
            # 13. Retry Policy
            # ---------------------------------------------------------
            #
            should_retry = retry_policy.should_retry(
                attempt=attempt,
                failure_type=(final_failure_type),
            )

            if not should_retry:
                break

            #
            # ---------------------------------------------------------
            # 14. Retry 前 Cleanup Artifact
            # ---------------------------------------------------------
            #
            # 這一步是為了避免：
            #
            # Attempt 1:
            #   power.csv 產生
            #   validation fail
            #
            # Attempt 2:
            #   沒重新產生
            #
            # Validator 卻讀到 Attempt 1 的 stale file。
            #
            required_rules = [rule for rule in artifact_rules if rule.required]

            if required_rules:
                self.artifact_manager.cleanup_validation_targets(
                    run_dir=run_dir, rules=required_rules
                )

            #
            # ---------------------------------------------------------
            # 15. Retry Delay
            # ---------------------------------------------------------
            #
            # 不直接 time.sleep(delay_seconds)
            #
            # 因為 sleep 期間也要能被 cancel。
            #
            if retry_policy.delay_seconds > 0:
                cancelled_during_delay = self._wait_retry_delay(
                    delay_seconds=retry_policy.delay_seconds,
                    cancellation_token=cancellation_token,
                )

                if cancelled_during_delay:
                    step_cancelled = True
                    break

            #
            # loop 回到下一個 attempt
            #

        #
        # -------------------------------------------------------------
        # 16. Step Result
        # -------------------------------------------------------------
        #
        duration_seconds = time.perf_counter() - step_started_at

        return StepResult(
            stage=stage,
            name=step.name,
            command=step.command,
            success=step_success,
            cancelled=step_cancelled,
            attempts=len(attempt_results),
            attempt_results=attempt_results,
            duration_seconds=duration_seconds,
        )

    def _wait_retry_delay(
        self, delay_seconds: float, cancellation_token: CancellationToken
    ) -> bool:

        deadline = time.monotonic() + delay_seconds

        while True:

            if cancellation_token.is_cancelled:
                return True

            remaining = deadline - time.monotonic()

            if remaining <= 0:
                return False

            time.sleep(min(0.1, remaining))

    def _run_cleanup(
        self,
        *,
        config: RunnerConfig,
        run_dir: Path,
        step_results: list[StepResult],
        run_setup_completed: bool,
    ) -> CleanupSummary:

        cleanup_scope = CleanupScope.create(
            timeout_seconds=config.cleanup_timeout_seconds,
        )

        attempted = False

        failed = False

        errors: list[tuple[str, BaseException]] = []

        try:

            cleanup_scope.start()

        except BaseException as exc:

            errors.append(("cleanup_start", exc))

        try:

            #
            # teardown only makes sense after
            # setup context was established.
            #
            # global teardown 永遠 best effort。
            #

            for stage in ("teardown", "global_teardown"):

                if stage == "teardown" and not run_setup_completed:

                    continue

                if cleanup_scope.cancellation_token.is_cancelled:

                    break

                attempted = True

                try:

                    success = self._run_stage(
                        stage=stage,
                        steps=getattr(config.lifecycle, stage).steps,
                        config=config,
                        run_dir=run_dir,
                        step_results=step_results,
                        stop_on_failure=False,
                        cancellation_token=cleanup_scope.cancellation_token,
                    )

                    failed = failed or not success

                except BaseException as exc:

                    errors.append((stage, exc))

        finally:

            try:

                cleanup_scope.stop()

            except BaseException as exc:

                errors.append(("cleanup_stop", exc))

        if errors:

            raise_failures(errors)

        cleanup_token = cleanup_scope.cancellation_token

        timed_out = cleanup_token.reason == CancellationReason.CLEANUP_TIMEOUT

        return CleanupSummary(
            attempted=attempted,
            timed_out=timed_out,
            failed=failed or timed_out,
            cancellation_reason=(
                cleanup_token.reason.value if cleanup_token.reason is not None else None
            ),
        )

    def _build_run_result(
        self,
        config: RunnerConfig,
        run_dir: Path,
        step_results: List[StepResult],
        artifact_results: List[ArtifactValidationResult],
        cleanup_summary: CleanupSummary,
        started_at: datetime,
        finished_at: datetime,
        duration_seconds: float,
        cancellation_token: CancellationToken,
    ) -> RunResult:

        configured_steps = self._count_configured_steps(config)

        executed_steps = len(step_results)

        passed_steps = sum(1 for result in step_results if result.success)

        cancelled_steps = sum(1 for result in step_results if result.cancelled)

        failed_steps = sum(
            1 for result in step_results if not result.success and not result.cancelled
        )

        skipped_steps = configured_steps - executed_steps

        configured_artifact_rules = len(artifact_results)

        passed_artifact_rules = sum(1 for result in artifact_results if result.passed)

        failed_artifact_rules = sum(1 for result in artifact_results if not result.passed)

        failed_required_artifact_rules = sum(
            1 for result in artifact_results if (result.required and not result.passed)
        )

        status = calculate_run_status(
            cancellation_reason=cancellation_token.reason,
            cleanup_failed=cleanup_summary.failed,
            failed_steps=failed_steps,
            cancelled_steps=cancelled_steps,
            skipped_steps=skipped_steps,
            failed_required_artifact_rules=failed_required_artifact_rules,
        )

        metadata = RunMetadata(
            test_case_id=config.test_case.id,
            test_case_name=config.test_case.name,
            test_case_description=config.test_case.description,
            device_serial=config.device.serial,
            device_product=config.device.product,
            device_build=config.device.build,
            runner_version=self.VERSION,
            started_at=started_at.isoformat(),
            finished_at=finished_at.isoformat(),
            cancel_requested=cancellation_token.is_cancelled,
            cancel_reason=(
                cancellation_token.reason.value if cancellation_token.reason is not None else None
            ),
            run_timeout_seconds=config.run_timeout_seconds,
            run_timed_out=(cancellation_token.reason == CancellationReason.RUN_TIMEOUT),
        )

        summary = ExecutionSummary(
            status=status,
            configured_steps=configured_steps,
            executed_steps=executed_steps,
            passed_steps=passed_steps,
            failed_steps=failed_steps,
            cancelled_steps=cancelled_steps,
            skipped_steps=skipped_steps,
            configured_artifact_rules=(configured_artifact_rules),
            passed_artifact_rules=(passed_artifact_rules),
            failed_artifact_rules=(failed_artifact_rules),
            failed_required_artifact_rules=(failed_required_artifact_rules),
            duration_seconds=duration_seconds,
        )

        run_reuslt = RunResult(
            metadata=metadata,
            summary=summary,
            cleanup_summary=cleanup_summary,
            step_results=step_results,
            artifact_validation_results=(artifact_results),
            artifact_dir=str(run_dir),
        )

        return run_reuslt

    @staticmethod
    def _count_configured_steps(config: RunnerConfig) -> int:
        lifecycle = config.lifecycle

        return sum(
            len(steps)
            for steps in (
                lifecycle.global_setup.steps,
                lifecycle.setup.steps,
                lifecycle.scenario.steps,
                lifecycle.teardown.steps,
                lifecycle.global_teardown.steps,
            )
        )

    @staticmethod
    def _get_rules_for_step(
        step_name: str,
        config: RunnerConfig,
    ) -> List[ArtifactValidationRule]:

        return [rule for rule in config.artifact.validation.rules if rule.after_step == step_name]

    @staticmethod
    def _get_required_artifact_results(
        artifact_results: List[ArtifactValidationResult],
    ) -> List[ArtifactValidationResult]:

        return [result for result in artifact_results if result.required]
