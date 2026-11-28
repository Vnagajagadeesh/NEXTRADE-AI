"""NEXTRADE AI - Order Model.

All orders represent simulated paper trades.
"""

import datetime
from enum import Enum
from sqlalchemy import Column, Integer, Float, String, Boolean, DateTime, ForeignKey, Enum as SQLEnum
from sqlalchemy.orm import relationship

from app.database import Base


class OrderSide(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"


class OrderStatus(str, Enum):
    PENDING = "PENDING"
    FILLED = "FILLED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


class Order(Base):
    """Simulated Paper Order entity."""

    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(String(64), unique=True, index=True, nullable=False)
    portfolio_id = Column(Integer, ForeignKey("portfolios.id"), nullable=False, index=True)
    symbol = Column(String(50), nullable=False, index=True)
    side = Column(SQLEnum(OrderSide), nullable=False)
    order_type = Column(SQLEnum(OrderType), default=OrderType.MARKET, nullable=False)
    quantity = Column(Integer, nullable=False)
    price = Column(Float, nullable=False)  # Limit price or requested price
    execution_price = Column(Float, default=0.0, nullable=False)
    status = Column(SQLEnum(OrderStatus), default=OrderStatus.PENDING, nullable=False)
    rejection_reason = Column(String(255), nullable=True)

    # Mandatory flag certifying paper trade only
    is_paper = Column(Boolean, default=True, nullable=False)

    client_order_id = Column(String(64), unique=True, nullable=True, index=True)  # Idempotency token
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime,
        default=datetime.datetime.utcnow,
        onupdate=datetime.datetime.utcnow,
        nullable=False,
    )

    portfolio = relationship("Portfolio", back_populates="orders")
    trades = relationship("Trade", back_populates="order")
