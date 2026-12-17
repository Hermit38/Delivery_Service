"""Тесты привязки посылки к транспортной компании (Этап 8, п. 36).

Гарантия «первая обратившаяся компания закрепляет посылку за собой»
обеспечивается атомарным UPDATE ... WHERE company_id IS NULL: при гонке
успешен ровно один запрос, остальные получают 409 Conflict.
"""

import asyncio
import uuid

from conftest import register_parcel
from httpx import AsyncClient


async def test_bind_company_success(client: AsyncClient) -> None:
    """Успешная привязка: 200, company_id в ответе и в данных посылки."""
    parcel_id = await register_parcel(client)

    response = await client.post(f"/parcels/{parcel_id}/bind", json={"company_id": 42})
    assert response.status_code == 200, response.text
    assert response.json()["company_id"] == 42

    parcel = (await client.get(f"/parcels/{parcel_id}")).json()
    assert parcel["company_id"] == 42


async def test_bind_company_conflict(client: AsyncClient) -> None:
    """Повторная привязка (даже той же компанией) — 409 в едином формате."""
    parcel_id = await register_parcel(client)

    response = await client.post(f"/parcels/{parcel_id}/bind", json={"company_id": 1})
    assert response.status_code == 200

    response = await client.post(f"/parcels/{parcel_id}/bind", json={"company_id": 2})
    assert response.status_code == 409, response.text
    error = response.json()["error"]
    assert error["code"] == "conflict"

    parcel = (await client.get(f"/parcels/{parcel_id}")).json()
    assert parcel["company_id"] == 1


async def test_bind_company_parcel_not_found(client: AsyncClient) -> None:
    """Несуществующая посылка — 404 в едином формате."""
    response = await client.post(f"/parcels/{uuid.uuid4()}/bind", json={"company_id": 1})
    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "not_found"


async def test_bind_company_invalid_id(client: AsyncClient) -> None:
    """id компании — положительное число: 0 и отрицательные не проходят."""
    parcel_id = await register_parcel(client)

    for company_id in (0, -5):
        response = await client.post(f"/parcels/{parcel_id}/bind", json={"company_id": company_id})
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "validation_error"

    parcel = (await client.get(f"/parcels/{parcel_id}")).json()
    assert parcel["company_id"] is None


async def test_bind_company_race_single_winner(client: AsyncClient) -> None:
    """Гонка привязок: из конкурентных запросов успешен ровно один."""
    parcel_id = await register_parcel(client)

    companies = list(range(1, 11))
    responses = await asyncio.gather(
        *(
            client.post(f"/parcels/{parcel_id}/bind", json={"company_id": company_id})
            for company_id in companies
        )
    )
    by_status = {}
    for response in responses:
        by_status.setdefault(response.status_code, []).append(response.json())

    assert set(by_status) == {200, 409}, by_status
    assert len(by_status[200]) == 1
    assert len(by_status[409]) == len(companies) - 1

    winner = by_status[200][0]["company_id"]
    parcel = (await client.get(f"/parcels/{parcel_id}")).json()
    assert parcel["company_id"] == winner
