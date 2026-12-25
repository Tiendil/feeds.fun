import asyncio
import contextlib
import datetime
import json
import uuid
from typing import cast

import pytest
import typer
from pytest_mock import MockerFixture
from typer.testing import CliRunner

from ffun.audit.entities import AuditEntityKind
from ffun.benefits.entities import (
    ADMIN_BENEFIT_SOURCE_ID,
    BenefitParameterId,
    BenefitSourceTransactionId,
    BenefitSubscriptionRefreshCommand,
    BenefitSubscriptionRefreshOutcome,
    BenefitSubscriptionRefreshResult,
    BenefitTransactionApplicationResult,
    InternalTarget,
    NewTarget,
)
from ffun.benefits.tests.make import (
    make_one_time_purchase_transaction_command,
    make_subscription_snapshot,
    make_transaction_command,
)
from ffun.cli.commands import benefits
from ffun.core import errors as core_errors
from ffun.domain.entities import (
    BenefitId,
    BenefitTransactionId,
    OneTimePurchaseId,
    ProviderStatus,
    SerializedId,
    SubscriptionId,
    UserId,
)
from ffun.one_time_purchases.entities import PurchaseStatus
from ffun.one_time_purchases.tests.make import make_purchase_snapshot
from ffun.subscriptions.entities import SubscriptionStatusId


class TestOptionOrCreationDefault:
    def test_provided_value(self) -> None:
        assert (
            benefits.option_or_creation_default(
                "provided",
                target_id=uuid.uuid4(),
                option_name="--value",
                creation_default="default",
            )
            == "provided"
        )

    def test_new_target_uses_creation_default(self) -> None:
        assert (
            benefits.option_or_creation_default(
                None,
                target_id=None,
                option_name="--value",
                creation_default="default",
            )
            == "default"
        )

    def test_existing_target_requires_value(self) -> None:
        with pytest.raises(
            typer.BadParameter, match="--value is required when applying a snapshot to an existing target"
        ):
            benefits.option_or_creation_default(
                None,
                target_id=uuid.uuid4(),
                option_name="--value",
                creation_default="default",
            )


class TestRunAsyncCommand:
    @pytest.mark.asyncio
    async def test_success(self) -> None:
        called = False

        async def command() -> None:
            nonlocal called
            called = True

        await asyncio.to_thread(benefits.run_async_command, command())

        assert called

    @pytest.mark.asyncio
    async def test_project_error_exits_nonzero(self, capsys: pytest.CaptureFixture[str]) -> None:
        async def command() -> None:
            raise core_errors.CoreError(reason="invalid command")

        with pytest.raises(typer.Exit) as raised:
            await asyncio.to_thread(benefits.run_async_command, command())

        assert raised.value.exit_code == 1
        assert "CoreError" in capsys.readouterr().err

    @pytest.mark.asyncio
    async def test_unexpected_error_propagates(self) -> None:
        async def command() -> None:
            raise RuntimeError("unexpected command failure")

        with pytest.raises(RuntimeError, match="unexpected command failure"):
            await asyncio.to_thread(benefits.run_async_command, command())


class TestBenefitParametersFromOptions:
    def test_empty(self) -> None:
        assert benefits.benefit_parameters_from_options([]) == {}

    def test_normalizes_names_and_integer_values(self) -> None:
        assert benefits.benefit_parameters_from_options([" quantity = 500", "bonus=25"]) == {
            BenefitParameterId("quantity"): 500,
            BenefitParameterId("bonus"): 25,
        }

    @pytest.mark.parametrize("option", ["quantity", "=10", "quantity=not-an-integer"])
    def test_rejects_invalid_option(self, option: str) -> None:
        with pytest.raises(typer.BadParameter, match="expected NAME=INTEGER"):
            benefits.benefit_parameters_from_options([option])

    def test_rejects_duplicate_normalized_name(self) -> None:
        with pytest.raises(typer.BadParameter, match="duplicate benefit parameter"):
            benefits.benefit_parameters_from_options(["quantity=10", " quantity =20"])


class TestPurchaseStatusFromName:
    @pytest.mark.parametrize("status", list(PurchaseStatus))
    def test_registered_name(self, status: PurchaseStatus) -> None:
        assert benefits.purchase_status_from_name(status.name) == status

    @pytest.mark.parametrize("raw_status", ["", "unknown", str(PurchaseStatus.completed.value)])
    def test_rejects_unknown_name(self, raw_status: str) -> None:
        with pytest.raises(typer.BadParameter):
            benefits.purchase_status_from_name(raw_status)


class TestRunApplySubscription:
    @pytest.mark.asyncio
    async def test_submits_normalized_inputs_as_administrator(
        self,
        mocker: MockerFixture,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        mocker.patch("ffun.cli.commands.benefits.with_app", return_value=contextlib.nullcontext())
        snapshot = make_subscription_snapshot()
        transaction = make_transaction_command()
        actor_id = SerializedId("administrator@example.com")
        result = BenefitTransactionApplicationResult[SubscriptionId](
            transaction_id=BenefitTransactionId(uuid.uuid4()),
            transaction_created=True,
            target_id=SubscriptionId(uuid.uuid4()),
        )
        apply = mocker.patch.object(
            benefits.benefits_domain,
            "apply_subscription_transaction",
            return_value=result,
        )

        await benefits.run_apply_subscription(snapshot, transaction, actor_id)

        apply.assert_awaited_once_with(
            snapshot,
            transaction,
            actor_kind=AuditEntityKind.admin,
            actor_id=actor_id,
        )
        expected_payload: dict[str, object] = {
            "transaction_id": str(result.transaction_id),
            "transaction_created": result.transaction_created,
            "target_id": str(result.target_id),
            "source_transaction_id": str(transaction.source_transaction_id),
        }
        assert capsys.readouterr().out == json.dumps(expected_payload) + "\n"


class TestRunApplyOneTimePurchase:
    @pytest.mark.asyncio
    async def test_submits_normalized_inputs_as_administrator(
        self,
        mocker: MockerFixture,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        mocker.patch("ffun.cli.commands.benefits.with_app", return_value=contextlib.nullcontext())
        snapshot = make_purchase_snapshot()
        parameters = {BenefitParameterId("quantity"): 100}
        transaction = make_one_time_purchase_transaction_command()
        actor_id = SerializedId("administrator@example.com")
        result = BenefitTransactionApplicationResult[OneTimePurchaseId](
            transaction_id=BenefitTransactionId(uuid.uuid4()),
            transaction_created=True,
            target_id=OneTimePurchaseId(uuid.uuid4()),
        )
        apply = mocker.patch.object(
            benefits.benefits_domain,
            "apply_one_time_purchase_transaction",
            return_value=result,
        )

        await benefits.run_apply_one_time_purchase(snapshot, parameters, transaction, actor_id)

        apply.assert_awaited_once_with(
            snapshot,
            parameters,
            transaction,
            actor_kind=AuditEntityKind.admin,
            actor_id=actor_id,
        )
        expected_payload: dict[str, object] = {
            "transaction_id": str(result.transaction_id),
            "transaction_created": result.transaction_created,
            "target_id": str(result.target_id),
            "source_transaction_id": str(transaction.source_transaction_id),
        }
        assert capsys.readouterr().out == json.dumps(expected_payload) + "\n"


class TestRunRefreshSubscriptions:
    @pytest.mark.asyncio
    async def test_submits_refresh_as_administrator_and_prints_summary(
        self,
        mocker: MockerFixture,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        mocker.patch("ffun.cli.commands.benefits.with_app", return_value=contextlib.nullcontext())
        command = BenefitSubscriptionRefreshCommand(
            source_id=ADMIN_BENEFIT_SOURCE_ID,
            benefit_id=BenefitId("supporter"),
            effective_at=datetime.datetime.now(tz=datetime.UTC),
        )
        actor_id = SerializedId("administrator@example.com")
        updated = BenefitSubscriptionRefreshResult(
            subscription_id=SubscriptionId(uuid.uuid4()),
            outcome=BenefitSubscriptionRefreshOutcome.updated,
            transaction_id=BenefitTransactionId(uuid.uuid4()),
        )
        unchanged = BenefitSubscriptionRefreshResult(
            subscription_id=SubscriptionId(uuid.uuid4()),
            outcome=BenefitSubscriptionRefreshOutcome.unchanged,
        )
        ineligible = BenefitSubscriptionRefreshResult(
            subscription_id=SubscriptionId(uuid.uuid4()),
            outcome=BenefitSubscriptionRefreshOutcome.ineligible,
        )
        results: list[BenefitSubscriptionRefreshResult] = [updated, unchanged, ineligible]
        refresh = mocker.patch.object(
            benefits.benefits_domain,
            "refresh_subscription_entitlements",
            return_value=results,
        )

        await benefits.run_refresh_subscriptions(command, actor_id)

        refresh.assert_awaited_once_with(
            command,
            actor_kind=AuditEntityKind.admin,
            actor_id=actor_id,
        )
        payload = cast(dict[str, object], json.loads(capsys.readouterr().out))
        assert payload == {
            "benefit_id": command.benefit_id,
            "candidates": 3,
            "updated": 1,
            "unchanged": 1,
            "ineligible": 1,
            "results": [
                {
                    "subscription_id": str(updated.subscription_id),
                    "outcome": "updated",
                    "transaction_id": str(updated.transaction_id),
                },
                {
                    "subscription_id": str(unchanged.subscription_id),
                    "outcome": "unchanged",
                    "transaction_id": None,
                },
                {
                    "subscription_id": str(ineligible.subscription_id),
                    "outcome": "ineligible",
                    "transaction_id": None,
                },
            ],
        }

    @pytest.mark.asyncio
    async def test_prints_empty_summary(
        self,
        mocker: MockerFixture,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        mocker.patch("ffun.cli.commands.benefits.with_app", return_value=contextlib.nullcontext())
        command = BenefitSubscriptionRefreshCommand(
            source_id=ADMIN_BENEFIT_SOURCE_ID,
            benefit_id=BenefitId("supporter"),
            effective_at=datetime.datetime.now(tz=datetime.UTC),
        )
        actor_id = SerializedId("administrator@example.com")
        results: list[BenefitSubscriptionRefreshResult] = []
        mocker.patch.object(
            benefits.benefits_domain,
            "refresh_subscription_entitlements",
            return_value=results,
        )

        await benefits.run_refresh_subscriptions(command, actor_id)

        payload = cast(dict[str, object], json.loads(capsys.readouterr().out))
        assert payload == {
            "benefit_id": command.benefit_id,
            "candidates": 0,
            "updated": 0,
            "unchanged": 0,
            "ineligible": 0,
            "results": [],
        }


class TestApplySubscription:
    @pytest.mark.asyncio
    async def test_new_target_uses_administrative_defaults(self, mocker: MockerFixture) -> None:
        received: list[tuple[object, object, SerializedId]] = []

        async def run_apply_subscription(
            snapshot: object,
            transaction: object,
            actor_id: SerializedId,
        ) -> None:
            received.append((snapshot, transaction, actor_id))

        operation_time = datetime.datetime.now(tz=datetime.UTC)
        user_id = uuid.uuid4()
        source_transaction_id = uuid.uuid4()
        mocker.patch.object(benefits.core_utils, "now", return_value=operation_time)
        mocker.patch.object(benefits.uuid, "uuid4", return_value=source_transaction_id)
        mocker.patch.object(benefits, "run_apply_subscription", side_effect=run_apply_subscription)

        arguments = ["apply-subscription", "--user-id", str(user_id), "--benefit-id", "supporter"]
        result = await asyncio.to_thread(lambda: CliRunner().invoke(benefits.cli_app, arguments))

        assert result.exit_code == 0, result.output
        assert len(received) == 1
        snapshot, transaction, actor_id = received[0]
        period_end = operation_time + datetime.timedelta(days=31)
        assert snapshot == make_subscription_snapshot(
            user_id=UserId(user_id),
            benefit_id=BenefitId("supporter"),
            status=SubscriptionStatusId.active,
            provider_status=ProviderStatus("active"),
            started_at=operation_time,
            period_starts_at=operation_time,
            period_ends_at=period_end,
            expected_renewal_at=None,
            ends_at=period_end,
            provider_updated_at=operation_time,
        )
        assert transaction == make_transaction_command(
            source_id=ADMIN_BENEFIT_SOURCE_ID,
            source_transaction_id=BenefitSourceTransactionId(source_transaction_id),
            target=NewTarget(),
            effective_at=operation_time,
        )
        assert actor_id == benefits.DEFAULT_ADMIN_ACTOR_ID

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("selected_subscription_id", "options", "expected_end_days"),
        [
            pytest.param(None, {}, 29, id="new-explicit-period"),
            pytest.param(None, {"--ends-at": 60}, 60, id="new-explicit-end"),
            pytest.param(None, {"--expected-renewal-at": 29}, None, id="new-expected-renewal"),
            pytest.param(None, {"--ends-at": 60, "--expected-renewal-at": 29}, 60, id="new-both-dates"),
            pytest.param(uuid.uuid4(), {"--expected-renewal-at": 29}, None, id="update-expected-renewal"),
            pytest.param(uuid.uuid4(), {}, None, id="update-no-end"),
        ],
    )
    async def test_builds_and_runs_normalized_command(
        self,
        selected_subscription_id: uuid.UUID | None,
        options: dict[str, int],
        expected_end_days: int | None,
        mocker: MockerFixture,
    ) -> None:
        received: list[
            tuple[
                object,
                object,
                SerializedId,
            ]
        ] = []

        async def run_apply_subscription(
            snapshot: object,
            transaction: object,
            actor_id: SerializedId,
        ) -> None:
            received.append((snapshot, transaction, actor_id))

        mocker.patch.object(benefits, "run_apply_subscription", side_effect=run_apply_subscription)
        now = datetime.datetime.now(tz=datetime.UTC).replace(microsecond=123456)
        mocker.patch.object(benefits.core_utils, "now", return_value=now)
        user_id = uuid.uuid4()
        source_transaction_id = uuid.uuid4()

        started_at = now.replace(microsecond=0) - datetime.timedelta(days=30)
        period_start = now - datetime.timedelta(days=1)
        period_end = now + datetime.timedelta(days=29)
        arguments = [
            "apply-subscription",
            "--user-id",
            str(user_id),
            "--benefit-id",
            "supporter",
            "--status",
            "active",
            "--provider-status",
            "active-at-provider",
            "--started-at",
            started_at.isoformat(),
            "--period-starts-at",
            period_start.isoformat(),
            "--period-ends-at",
            period_end.isoformat(),
            "--provider-updated-at",
            now.isoformat(),
            "--source-transaction-id",
            str(source_transaction_id),
            "--actor-id",
            "administrator@example.com",
        ]
        if selected_subscription_id is not None:
            arguments.extend(["--subscription-id", str(selected_subscription_id)])
        for option, days in options.items():
            arguments.extend([option, (now + datetime.timedelta(days=days)).isoformat()])

        result = await asyncio.to_thread(lambda: CliRunner().invoke(benefits.cli_app, arguments))

        assert result.exit_code == 0, result.output
        assert len(received) == 1
        snapshot, transaction, actor_id = received[0]
        assert snapshot == make_subscription_snapshot(
            user_id=UserId(user_id),
            benefit_id=BenefitId("supporter"),
            status=SubscriptionStatusId.active,
            provider_status="active-at-provider",
            started_at=started_at,
            period_starts_at=period_start,
            period_ends_at=period_end,
            expected_renewal_at=period_end if "--expected-renewal-at" in options else None,
            ends_at=now + datetime.timedelta(days=expected_end_days) if expected_end_days is not None else None,
            provider_updated_at=now,
        )
        assert transaction == make_transaction_command(
            source_id=ADMIN_BENEFIT_SOURCE_ID,
            source_transaction_id=BenefitSourceTransactionId(source_transaction_id),
            target=(
                InternalTarget(internal_id=SubscriptionId(selected_subscription_id))
                if selected_subscription_id is not None
                else NewTarget()
            ),
            effective_at=now,
        )
        assert actor_id == SerializedId("administrator@example.com")

    def test_rejects_end_without_utc_offset(self, mocker: MockerFixture) -> None:
        apply = mocker.patch.object(benefits, "run_apply_subscription")
        end = datetime.datetime.now(tz=datetime.UTC) + datetime.timedelta(days=31)
        result = CliRunner().invoke(
            benefits.cli_app,
            [
                "apply-subscription",
                "--user-id",
                str(uuid.uuid4()),
                "--benefit-id",
                "supporter",
                "--ends-at",
                end.replace(tzinfo=None).isoformat(),
            ],
        )

        assert result.exit_code == 2, result.output
        apply.assert_not_called()

    def test_rejects_invalid_snapshot(self) -> None:
        now = datetime.datetime.now(tz=datetime.UTC)

        with pytest.raises(typer.BadParameter, match="invalid subscription snapshot"):
            benefits.apply_subscription(
                user_id=uuid.uuid4(),
                benefit_id="supporter",
                status="active",
                provider_status="active",
                started_at=now.replace(tzinfo=None),
                period_starts_at=now,
                period_ends_at=now + datetime.timedelta(days=1),
                provider_updated_at=now,
                source_transaction_id=uuid.uuid4(),
                actor_id="administrator@example.com",
                subscription_id=None,
                expected_renewal_at=None,
                ends_at=None,
            )


class TestApplyOneTimePurchase:
    @pytest.mark.asyncio
    async def test_new_target_uses_administrative_defaults(self, mocker: MockerFixture) -> None:
        received: list[tuple[object, object, object, SerializedId]] = []

        async def run_apply_one_time_purchase(
            snapshot: object,
            parameters: object,
            transaction: object,
            actor_id: SerializedId,
        ) -> None:
            received.append((snapshot, parameters, transaction, actor_id))

        operation_time = datetime.datetime.now(tz=datetime.UTC)
        user_id = uuid.uuid4()
        source_transaction_id = uuid.uuid4()
        mocker.patch.object(benefits.core_utils, "now", return_value=operation_time)
        mocker.patch.object(benefits.uuid, "uuid4", return_value=source_transaction_id)
        mocker.patch.object(benefits, "run_apply_one_time_purchase", side_effect=run_apply_one_time_purchase)

        await asyncio.to_thread(
            benefits.apply_one_time_purchase,
            user_id=user_id,
            benefit_id="lifetime-tokens",
            status=None,
            provider_status=None,
            purchased_at=None,
            provider_updated_at=None,
            source_transaction_id=None,
            actor_id=str(benefits.DEFAULT_ADMIN_ACTOR_ID),
            parameters=None,
            one_time_purchase_id=None,
        )

        assert len(received) == 1
        snapshot, parameters, transaction, actor_id = received[0]
        assert snapshot == make_purchase_snapshot(
            user_id=UserId(user_id),
            benefit_id=BenefitId("lifetime-tokens"),
            status=PurchaseStatus.completed,
            provider_status=ProviderStatus("completed"),
            purchased_at=operation_time,
            provider_updated_at=operation_time,
        )
        assert parameters == {}
        assert transaction == make_one_time_purchase_transaction_command(
            source_id=ADMIN_BENEFIT_SOURCE_ID,
            source_transaction_id=BenefitSourceTransactionId(source_transaction_id),
            target=NewTarget(),
            effective_at=operation_time,
        )
        assert actor_id == benefits.DEFAULT_ADMIN_ACTOR_ID

    @pytest.mark.asyncio
    @pytest.mark.parametrize("selected_purchase_id", [None, uuid.uuid4()])
    async def test_builds_and_runs_normalized_command(
        self,
        selected_purchase_id: uuid.UUID | None,
        mocker: MockerFixture,
    ) -> None:
        received: list[tuple[object, object, object, SerializedId]] = []

        async def run_apply_one_time_purchase(
            snapshot: object,
            parameters: object,
            transaction: object,
            actor_id: SerializedId,
        ) -> None:
            received.append((snapshot, parameters, transaction, actor_id))

        mocker.patch.object(benefits, "run_apply_one_time_purchase", side_effect=run_apply_one_time_purchase)
        now = datetime.datetime.now(tz=datetime.UTC)
        mocker.patch.object(benefits.core_utils, "now", return_value=now)
        user_id = uuid.uuid4()
        source_transaction_id = uuid.uuid4()

        await asyncio.to_thread(
            benefits.apply_one_time_purchase,
            user_id=user_id,
            benefit_id="lifetime-tokens",
            status="completed",
            provider_status="paid",
            purchased_at=now - datetime.timedelta(days=1),
            provider_updated_at=now,
            source_transaction_id=source_transaction_id,
            actor_id="administrator@example.com",
            parameters=["quantity=500"],
            one_time_purchase_id=selected_purchase_id,
        )

        assert len(received) == 1
        snapshot, parameters, transaction, actor_id = received[0]
        assert snapshot == make_purchase_snapshot(
            user_id=UserId(user_id),
            benefit_id=BenefitId("lifetime-tokens"),
            status=PurchaseStatus.completed,
            provider_status=ProviderStatus("paid"),
            purchased_at=now - datetime.timedelta(days=1),
            provider_updated_at=now,
        )
        assert parameters == {BenefitParameterId("quantity"): 500}
        assert transaction == make_one_time_purchase_transaction_command(
            source_id=ADMIN_BENEFIT_SOURCE_ID,
            source_transaction_id=BenefitSourceTransactionId(source_transaction_id),
            target=(
                InternalTarget(internal_id=OneTimePurchaseId(selected_purchase_id))
                if selected_purchase_id is not None
                else NewTarget()
            ),
            effective_at=now,
        )
        assert actor_id == SerializedId("administrator@example.com")

    def test_rejects_invalid_snapshot(self) -> None:
        now = datetime.datetime.now(tz=datetime.UTC)

        with pytest.raises(typer.BadParameter, match="invalid one-time-purchase benefit parameters"):
            benefits.apply_one_time_purchase(
                user_id=uuid.uuid4(),
                benefit_id="lifetime-tokens",
                status="completed",
                provider_status="paid",
                purchased_at=now.replace(tzinfo=None),
                provider_updated_at=now,
                source_transaction_id=uuid.uuid4(),
                actor_id="administrator@example.com",
                parameters=["quantity=500"],
                one_time_purchase_id=None,
            )


class TestRefreshSubscriptions:
    @pytest.mark.asyncio
    async def test_builds_and_runs_normalized_command(self, mocker: MockerFixture) -> None:
        received: list[tuple[object, SerializedId]] = []

        async def run_refresh_subscriptions(
            command: object,
            actor_id: SerializedId,
        ) -> None:
            received.append((command, actor_id))

        operation_time = datetime.datetime.now(tz=datetime.UTC)
        mocker.patch.object(benefits.core_utils, "now", return_value=operation_time)
        mocker.patch.object(benefits, "run_refresh_subscriptions", side_effect=run_refresh_subscriptions)

        await asyncio.to_thread(
            benefits.refresh_subscriptions,
            benefit_id="supporter",
            actor_id="administrator@example.com",
        )

        assert received == [
            (
                BenefitSubscriptionRefreshCommand(
                    source_id=ADMIN_BENEFIT_SOURCE_ID,
                    benefit_id=BenefitId("supporter"),
                    effective_at=operation_time,
                ),
                SerializedId("administrator@example.com"),
            )
        ]
