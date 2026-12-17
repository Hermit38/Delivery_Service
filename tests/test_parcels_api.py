"""Тесты API посылок: регистрация, типы, список, получение по id."""

import uuid

from conftest import register_parcel
from httpx import AsyncClient
from sqlalchemy import update

from delivery_service.models import Parcel

PARCEL_PAYLOAD = {
    "name": "Куртка зимняя",
    "weight": 1.5,
    "type_id": 1,
    "content_value_usd": 120.50,
}


# --- Регистрация ---


async def test_register_parcel_returns_id(client: AsyncClient) -> None:
    """Успешная регистрация возвращает 201 и валидный UUID посылки."""
    response = await client.post("/parcels", json=PARCEL_PAYLOAD)
    assert response.status_code == 201
    parcel_id = response.json()["id"]
    assert uuid.UUID(parcel_id)  # не падает — значит валидный UUID


async def test_register_parcel_validation_error_format(client: AsyncClient) -> None:
    """Невалидные данные → 422 в стандартном формате с разбором полей."""
    response = await client.post(
        "/parcels",
        json={"name": "", "weight": -1, "type_id": 0, "content_value_usd": -5},
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"

    fields = {detail["field"] for detail in error["details"]}
    assert {"body.name", "body.weight", "body.type_id", "body.content_value_usd"} <= fields


async def test_register_parcel_unknown_type_returns_404(client: AsyncClient) -> None:
    """Несуществующий тип посылки → 404."""
    response = await client.post("/parcels", json={**PARCEL_PAYLOAD, "type_id": 999})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


# --- Типы посылок ---


async def test_get_parcel_types(client: AsyncClient) -> None:
    """Справочник содержит 3 сидированных типа с id."""
    response = await client.get("/parcel-types")
    assert response.status_code == 200
    types = response.json()
    assert len(types) == 3
    assert {t["id"] for t in types} == {1, 2, 3}
    assert {t["name"] for t in types} == {"одежда", "электроника", "разное"}


# --- Список посылок ---


async def test_list_parcels_empty(client: AsyncClient) -> None:
    """Пустой список для новой сессии."""
    response = await client.get("/parcels")
    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0, "page": 1, "page_size": 10}


async def test_list_parcels_shows_not_calculated(client: AsyncClient) -> None:
    """Нерассчитанная стоимость доставки выводится как «Не рассчитано»."""
    await register_parcel(client)
    response = await client.get("/parcels")
    item = response.json()["items"][0]
    assert item["delivery_cost"] == "Не рассчитано"
    assert item["type_name"] == "одежда"  # имя типа, а не только id


async def test_list_parcels_pagination(client: AsyncClient) -> None:
    """Пагинация: page/page_size и корректный total."""
    for _ in range(3):
        await register_parcel(client)

    page1 = (await client.get("/parcels", params={"page": 1, "page_size": 2})).json()
    assert page1["total"] == 3
    assert len(page1["items"]) == 2

    page2 = (await client.get("/parcels", params={"page": 2, "page_size": 2})).json()
    assert len(page2["items"]) == 1

    # Страницы не пересекаются
    ids_page1 = {item["id"] for item in page1["items"]}
    ids_page2 = {item["id"] for item in page2["items"]}
    assert ids_page1.isdisjoint(ids_page2)


async def test_list_parcels_filter_by_type(client: AsyncClient) -> None:
    """Фильтр по типу посылки."""
    await register_parcel(client, type_id=1)
    await register_parcel(client, name="Ноутбук", type_id=2)

    response = await client.get("/parcels", params={"type_id": 2})
    data = response.json()
    assert data["total"] == 1
    assert all(item["type_id"] == 2 for item in data["items"])
    assert data["items"][0]["type_name"] == "электроника"


async def test_list_parcels_filter_has_delivery_cost(client: AsyncClient) -> None:
    """Фильтр по факту рассчитанной стоимости доставки."""
    from delivery_service.main import app

    parcel_id = await register_parcel(client)

    # Обе посылки без стоимости
    await register_parcel(client)
    data = (await client.get("/parcels", params={"has_delivery_cost": "false"})).json()
    assert data["total"] == 2
    data = (await client.get("/parcels", params={"has_delivery_cost": "true"})).json()
    assert data["total"] == 0

    # Проставляем стоимость одной посылке напрямую в БД
    async with app.state.db_session_factory() as session:
        await session.execute(
            update(Parcel).where(Parcel.id == uuid.UUID(parcel_id)).values(delivery_cost_rub=123.45)
        )
        await session.commit()

    data = (await client.get("/parcels", params={"has_delivery_cost": "true"})).json()
    assert data["total"] == 1
    assert data["items"][0]["delivery_cost"] == "123.45"


# --- Получение посылки по id ---


async def test_get_parcel_by_id(client: AsyncClient) -> None:
    """Полные данные своей посылки по id."""
    parcel_id = await register_parcel(client, **PARCEL_PAYLOAD)

    response = await client.get(f"/parcels/{parcel_id}")
    assert response.status_code == 200
    item = response.json()
    assert item["id"] == parcel_id
    assert item["name"] == PARCEL_PAYLOAD["name"]
    assert item["type_name"] == "одежда"
    assert item["delivery_cost"] == "Не рассчитано"


async def test_get_parcel_not_found(client: AsyncClient) -> None:
    """Несуществующий id → 404 в стандартном формате."""
    response = await client.get(f"/parcels/{uuid.uuid4()}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


# --- Изоляция сессий ---


async def test_session_isolation(client: AsyncClient) -> None:
    """Чужая посылка недоступна: 404 по id и пустой список."""
    parcel_id = await register_parcel(client)

    # Переключаемся на «другого пользователя»: сбрасываем cookie,
    # следующий запрос создаст новую сессию
    client.cookies.clear()
    await client.get("/health")

    response = await client.get(f"/parcels/{parcel_id}")
    assert response.status_code == 404

    data = (await client.get("/parcels")).json()
    assert data["total"] == 0


# --- Формат ошибок ---


async def test_unknown_route_standard_error_format(client: AsyncClient) -> None:
    """Несуществующий роут → 404 в стандартном формате ошибки."""
    response = await client.get("/no-such-route")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert "message" in error
