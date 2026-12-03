# SPDX-License-Identifier: EUPL-1.2
"""Synthetic ownership and cancellation tests for the BLE coordinator."""

import asyncio

import pytest

from myrun_training.ble.coordinator import BleCoordinator, OperationPreempted


@pytest.mark.asyncio
async def test_trainer_priority_with_offline_treadmill_blocks_treadmill_attempt():
    coord = BleCoordinator()
    coord.set_priority_offline(True)
    treadmill_started = asyncio.Event()
    async with coord.trainer_priority() as lease:
        async def treadmill():
            async with coord.operation('treadmill', priority=True):
                treadmill_started.set()

        task = asyncio.create_task(treadmill())
        async with coord.operation('trainer scan', priority=True, owner=lease):
            await asyncio.sleep(0)
            assert not treadmill_started.is_set()
        async with coord.operation('trainer connect', priority=True, owner=lease):
            await asyncio.sleep(0)
            assert not treadmill_started.is_set()
    await asyncio.wait_for(task, 1)
    assert treadmill_started.is_set()
    assert coord.priority_offline
    with pytest.raises(ValueError):
        async with coord.operation('expired', priority=True, owner=lease):
            pass


@pytest.mark.asyncio
async def test_trainer_preempts_normal_and_cancellation_releases_ownership():
    coord = BleCoordinator()
    started = asyncio.Event()
    async def normal():
        async with coord.operation('heart rate'):
            started.set()
            await asyncio.Event().wait()
    normal_task = asyncio.create_task(normal())
    await started.wait()
    trainer_started = asyncio.Event()
    async def trainer():
        async with coord.trainer_priority() as lease:
            async with coord.operation('trainer', priority=True, owner=lease):
                trainer_started.set()
                await asyncio.Event().wait()
    trainer_task = asyncio.create_task(trainer())
    await asyncio.wait_for(trainer_started.wait(), 1)
    with pytest.raises(OperationPreempted):
        await normal_task
    treadmill_started = asyncio.Event()
    async def treadmill():
        async with coord.operation('treadmill', priority=True):
            treadmill_started.set()
    treadmill_task = asyncio.create_task(treadmill())
    await asyncio.sleep(0)
    assert not treadmill_started.is_set()
    trainer_task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await trainer_task
    await asyncio.wait_for(treadmill_task, 1)
    assert treadmill_started.is_set()


@pytest.mark.asyncio
async def test_cancelled_waiting_owner_does_not_release_active_owner():
    coord = BleCoordinator()
    async with coord.trainer_priority() as lease:
        async def another_owner():
            async with coord.trainer_priority():
                pass
        task = asyncio.create_task(another_owner())
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        async with coord.operation('trainer', priority=True, owner=lease):
            pass
