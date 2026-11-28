"""NEXTRADE AI - Trade Model.

Records executed transactions with full Indian equity regulatory cost breakdown.
"""

import datetime
from sqlalchemy import Column, Integer, Float, String, Boolean, DateTime, ForeignKey, Enum as SQLEnum
from sqlalchemy.orm import relationship

from app.database import Base
from app.models.order import OrderSide


class Trade(Base):
    """Simulated Paper Trade Execution entity."""

    __tablename__ = "trades"

    id = Column(Integer, primary_key=True, index=True)
    trade_id = Column(String(64), unique=True, index=True, nullable=False)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    portfolio_id = Column(Integer, ForeignKey("portfolios.id"), nullable=False, index=True)
    symbol = Column(String(50), nullable=False, index=True)
    side = Column(SQLEnum(OrderSide), nullable=False)
    quantity = Column(Integer, nullable=False)
    price = Column(Float, nullable=False)

    # Financial and Regulatory Breakdown (Indian Market Simulation)
    gross_amount = Column(Float, nullable=False)
    brokerage = Column(Float, default=0.0, nullable=False)
    stt = Column(Float, default=0.0, nullable=False)  # Securities Transaction Tax
    exchange_charges = Column(Float, default=0.0, nullable=False)
    gst = Column(Float, default=0.0, nullable=False)  # Goods and Services Tax (18% on fees)
    stamp_duty = Column(Float, default=0.0, nullable=False)
    sebi_charges = Column(Float, default=0.0, nullable=False)
    total_charges = Column(Float, default=0.0, nullable=False)
    net_amount = Column(Float, nullable=False)  # Total cost to portfolio

    realized_pnl = Column(Float, default=0.0, nullable=False)

    # Certification flag
    is_paper = Column(Boolean, default=True, nullable=False)
    executed_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)

    portfolio = relationship("Portfolio", back_populates="trades")
    order = relationship("Order", back_populates="trades")
