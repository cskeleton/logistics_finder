"""统计数据服务"""
from sqlalchemy import func, select, and_, or_
from sqlalchemy.orm import Session
from datetime import date, datetime
from typing import List, Dict, Optional, Any
from .. import database


def normalize_goods_type(goods_type: str) -> str:
    """标准化货物类型（与 price_service 一致）"""
    if not goods_type:
        return ''

    # 移除空格
    goods_type = goods_type.strip()

    # 标准化货物类型
    if any(keyword in goods_type for keyword in ['全电动', '电动']):
        return '全电动'
    elif '配重' in goods_type:
        return '配重'
    elif '前移' in goods_type:
        return '前移'
    elif '大金刚' in goods_type:
        return '大金刚'
    elif '小金刚' in goods_type:
        return '小金刚'
    elif '半电动' in goods_type:
        return '半电动'

    return goods_type


async def get_available_provinces() -> List[str]:
    """获取所有省份列表"""
    with Session(database.engine) as session:
        result = session.execute(
            select(database.Shipment.province)
            .where(database.Shipment.province.isnot(None))
            .where(database.Shipment.province != "")
            .distinct()
            .order_by(database.Shipment.province)
        )
        return [row[0] for row in result]


async def get_cities_by_province(province: str) -> List[str]:
    """根据省份获取城市列表"""
    with Session(database.engine) as session:
        result = session.execute(
            select(database.Shipment.city)
            .where(database.Shipment.province == province)
            .where(database.Shipment.city.isnot(None))
            .where(database.Shipment.city != "")
            .distinct()
            .order_by(database.Shipment.city)
        )
        return [row[0] for row in result]


async def get_available_goods_types() -> List[str]:
    """获取所有货物类型列表"""
    with Session(database.engine) as session:
        result = session.execute(
            select(database.ShipmentItem.goods_type)
            .where(database.ShipmentItem.goods_type.isnot(None))
            .where(database.ShipmentItem.goods_type != "")
            .distinct()
            .order_by(database.ShipmentItem.goods_type)
        )
        return [row[0] for row in result]


async def get_date_range() -> Dict[str, Any]:
    """获取数据库中的日期范围"""
    with Session(database.engine) as session:
        result = session.execute(
            select(
                func.min(database.Shipment.shipping_date).label("min_date"),
                func.max(database.Shipment.shipping_date).label("max_date")
            )
        ).first()
        return {
            "min_date": result[0].isoformat() if result[0] else None,
            "max_date": result[1].isoformat() if result[1] else None
        }


def _build_goods_type_condition(goods_type: str):
    """
    为单个货物类型构建匹配条件
    
    Args:
        goods_type: 货物类型名称
        
    Returns:
        SQLAlchemy条件对象
    """
    if goods_type == "全电动":
        # "全电动"需要匹配包含"全电动"或"电动"的记录，但要排除"半电动"
        # 匹配：包含"全电动" 或 (包含"电动"但不包含"半电动")
        return or_(
            database.ShipmentItem.goods_type.like('%全电动%'),
            and_(
                database.ShipmentItem.goods_type.like('%电动%'),
                ~database.ShipmentItem.goods_type.like('%半电动%')
            )
        )
    elif goods_type == "other":
        # "其他"类型：排除所有标准类型
        standard_types = ["全电动", "配重", "前移", "大金刚", "小金刚", "半电动"]
        other_conditions = []
        for std_type in standard_types:
            if std_type == "全电动":
                # 排除"全电动"：包含"全电动" 或 (包含"电动"但不包含"半电动")
                other_conditions.append(database.ShipmentItem.goods_type.like('%全电动%'))
                other_conditions.append(
                    and_(
                        database.ShipmentItem.goods_type.like('%电动%'),
                        ~database.ShipmentItem.goods_type.like('%半电动%')
                    )
                )
            else:
                other_conditions.append(database.ShipmentItem.goods_type.like(f'%{std_type}%'))
        if other_conditions:
            return ~or_(*other_conditions)
        return None
    else:
        # 其他标准类型：直接模糊匹配
        return database.ShipmentItem.goods_type.like(f'%{goods_type}%')


async def get_statistics(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    province: Optional[str] = None,
    city: Optional[str] = None,
    goods_type: Optional[List[str]] = None
) -> Dict[str, Any]:
    """
    获取统计数据

    Args:
        start_date: 开始日期
        end_date: 结束日期
        province: 省份筛选
        city: 城市筛选
        goods_type: 货物类型筛选（使用标准类型名称），支持多个类型

    Returns:
        包含各类统计数据的字典
    """
    with Session(database.engine) as session:
        # 构建基础查询条件
        conditions = []

        if start_date:
            conditions.append(database.Shipment.shipping_date >= start_date)
        if end_date:
            conditions.append(database.Shipment.shipping_date <= end_date)
        if province:
            conditions.append(database.Shipment.province == province)
        if city:
            conditions.append(database.Shipment.city == city)

        # 货物类型筛选：支持多个类型，使用OR组合
        if goods_type:
            type_conditions = []
            for gt in goods_type:
                condition = _build_goods_type_condition(gt)
                if condition is not None:
                    type_conditions.append(condition)
            if type_conditions:
                # 多个类型之间使用OR连接
                conditions.append(or_(*type_conditions))

        # 关联 shipment_items 表进行查询
        base_query = select(database.Shipment).join(
            database.ShipmentItem,
            database.Shipment.id == database.ShipmentItem.shipment_id
        )
        if conditions:
            base_query = base_query.where(and_(*conditions))

        # 总运单数
        count_query = select(func.count(func.distinct(database.Shipment.id)))
        if conditions:
            count_query = count_query.select_from(database.Shipment).join(
                database.ShipmentItem,
                database.Shipment.id == database.ShipmentItem.shipment_id
            ).where(and_(*conditions))
        total_count = session.execute(count_query).scalar() or 0

        # 总发货量（件数之和）
        total_quantity_query = select(func.sum(database.ShipmentItem.quantity))
        if conditions:
            total_quantity_query = total_quantity_query.select_from(database.Shipment).join(
                database.ShipmentItem,
                database.Shipment.id == database.ShipmentItem.shipment_id
            ).where(and_(*conditions))
        total_quantity = session.execute(total_quantity_query).scalar() or 0

        # 价格统计
        price_stats_query = select(
            func.avg(database.Shipment.total_price).label("avg_price"),
            func.min(database.Shipment.total_price).label("min_price"),
            func.max(database.Shipment.total_price).label("max_price"),
            func.sum(database.Shipment.total_price).label("total_price")
        )
        if conditions:
            price_stats_query = price_stats_query.select_from(database.Shipment).join(
                database.ShipmentItem,
                database.Shipment.id == database.ShipmentItem.shipment_id
            ).where(and_(*conditions))
        price_stats = session.execute(price_stats_query).first()

        # 按地区统计（省份）
        province_stats = []
        if not province:  # 只有在没有筛选省份时才显示省份统计
            province_query = select(
                database.Shipment.province,
                func.count(func.distinct(database.Shipment.id)).label("count"),
                func.sum(database.Shipment.total_price).label("total_price"),
                func.avg(database.Shipment.total_price).label("avg_price")
            ).join(
                database.ShipmentItem,
                database.Shipment.id == database.ShipmentItem.shipment_id
            )
            # 应用除省份外的其他条件
            if start_date:
                province_query = province_query.where(database.Shipment.shipping_date >= start_date)
            if end_date:
                province_query = province_query.where(database.Shipment.shipping_date <= end_date)
            if city:
                province_query = province_query.where(database.Shipment.city == city)
            if goods_type:
                # 支持多个货物类型筛选
                type_conditions = []
                for gt in goods_type:
                    condition = _build_goods_type_condition(gt)
                    if condition is not None:
                        type_conditions.append(condition)
                if type_conditions:
                    province_query = province_query.where(or_(*type_conditions))
            province_query = province_query.group_by(database.Shipment.province).order_by(
                func.count(func.distinct(database.Shipment.id)).desc()
            )
            province_results = session.execute(province_query).all()
            province_stats = [
                {
                    "name": row[0] or "未知",
                    "count": row[1],
                    "total_price": float(row[2]) if row[2] else 0,
                    "avg_price": float(row[3]) if row[3] else 0
                }
                for row in province_results
            ]

        # 按城市统计（当选择省份时）
        city_stats = []
        if province:
            city_query = select(
                database.Shipment.city,
                func.count(func.distinct(database.Shipment.id)).label("count"),
                func.sum(database.Shipment.total_price).label("total_price"),
                func.avg(database.Shipment.total_price).label("avg_price")
            ).join(
                database.ShipmentItem,
                database.Shipment.id == database.ShipmentItem.shipment_id
            ).where(database.Shipment.province == province)
            # 应用除省份外的其他条件
            if start_date:
                city_query = city_query.where(database.Shipment.shipping_date >= start_date)
            if end_date:
                city_query = city_query.where(database.Shipment.shipping_date <= end_date)
            if city:
                city_query = city_query.where(database.Shipment.city == city)
            if goods_type:
                # 支持多个货物类型筛选
                type_conditions = []
                for gt in goods_type:
                    condition = _build_goods_type_condition(gt)
                    if condition is not None:
                        type_conditions.append(condition)
                if type_conditions:
                    city_query = city_query.where(or_(*type_conditions))
            city_query = city_query.group_by(database.Shipment.city).order_by(
                func.count(func.distinct(database.Shipment.id)).desc()
            )
            city_results = session.execute(city_query).all()
            city_stats = [
                {
                    "name": row[0] or "未知",
                    "count": row[1],
                    "total_price": float(row[2]) if row[2] else 0,
                    "avg_price": float(row[3]) if row[3] else 0
                }
                for row in city_results
            ]

        # 按货物类型统计（使用归一化逻辑）
        # 获取原始数据后进行归一化分组
        raw_goods_query = select(
            database.ShipmentItem.goods_type,
            database.ShipmentItem.quantity,
            database.ShipmentItem.shipment_id,
            database.Shipment.total_price
        ).join(
            database.Shipment,
            database.ShipmentItem.shipment_id == database.Shipment.id
        )
        # 应用除货物类型外的其他条件
        if start_date:
            raw_goods_query = raw_goods_query.where(database.Shipment.shipping_date >= start_date)
        if end_date:
            raw_goods_query = raw_goods_query.where(database.Shipment.shipping_date <= end_date)
        if province:
            raw_goods_query = raw_goods_query.where(database.Shipment.province == province)
        if city:
            raw_goods_query = raw_goods_query.where(database.Shipment.city == city)

        raw_goods_results = session.execute(raw_goods_query).all()

        # 在 Python 中进行归一化分组
        goods_type_dict = {}
        shipment_prices = {}  # 记录每个运单的价格用于计算平均价

        for row in raw_goods_results:
            raw_type, quantity, shipment_id, price = row
            normalized_type = normalize_goods_type(raw_type) if raw_type else "未知"

            if normalized_type not in goods_type_dict:
                goods_type_dict[normalized_type] = {"quantity": 0, "shipments": set()}
            goods_type_dict[normalized_type]["quantity"] += quantity
            goods_type_dict[normalized_type]["shipments"].add(shipment_id)
            shipment_prices[shipment_id] = price

        # 构建货物类型统计结果（按固定顺序）
        standard_types = ["全电动", "配重", "前移", "大金刚", "小金刚", "半电动"]
        goods_type_stats = []

        for std_type in standard_types:
            if std_type in goods_type_dict:
                data = goods_type_dict[std_type]
                # 计算平均价格
                prices = [shipment_prices[sid] for sid in data["shipments"]]
                avg_price = sum(prices) / len(prices) if prices else 0

                goods_type_stats.append({
                    "name": std_type,
                    "quantity": data["quantity"],
                    "count": len(data["shipments"]),
                    "avg_price": avg_price
                })

        # 添加"其他"类型（不在标准列表中的）
        other_types = {k: v for k, v in goods_type_dict.items() if k not in standard_types and k != "未知"}
        if other_types:
            total_quantity = sum(v["quantity"] for v in other_types.values())
            all_shipments = set()
            for v in other_types.values():
                all_shipments.update(v["shipments"])
            prices = [shipment_prices[sid] for sid in all_shipments]
            avg_price = sum(prices) / len(prices) if prices else 0

            goods_type_stats.append({
                "name": "其他",
                "quantity": total_quantity,
                "count": len(all_shipments),
                "avg_price": avg_price
            })

        # 按日期趋势统计（按月）
        date_trend_query = select(
            func.strftime('%Y-%m', database.Shipment.shipping_date).label("month"),
            func.count(func.distinct(database.Shipment.id)).label("count"),
            func.sum(database.ShipmentItem.quantity).label("quantity"),
            func.avg(database.Shipment.total_price).label("avg_price")
        ).join(
            database.ShipmentItem,
            database.Shipment.id == database.ShipmentItem.shipment_id
        )
        if conditions:
            date_trend_query = date_trend_query.where(and_(*conditions))
        date_trend_query = date_trend_query.group_by(
            func.strftime('%Y-%m', database.Shipment.shipping_date)
        ).order_by(func.strftime('%Y-%m', database.Shipment.shipping_date))
        date_trend_results = session.execute(date_trend_query).all()
        date_trend = [
            {
                "date": row[0],
                "count": row[1],
                "quantity": row[2],
                "avg_price": float(row[3]) if row[3] else 0
            }
            for row in date_trend_results
        ]

        return {
            "summary": {
                "total_count": total_count,
                "total_quantity": total_quantity,
                "avg_price": float(price_stats[0]) if price_stats[0] else 0,
                "min_price": float(price_stats[1]) if price_stats[1] else 0,
                "max_price": float(price_stats[2]) if price_stats[2] else 0,
                "total_price": float(price_stats[3]) if price_stats[3] else 0,
            },
            "by_province": province_stats,
            "by_city": city_stats,
            "by_goods_type": goods_type_stats,
            "date_trend": date_trend
        }
