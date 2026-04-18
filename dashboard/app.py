"""
FastAPI Web Dashboard for the Trading Bot.
Real-time monitoring, trade history, strategy performance, and bot controls.
"""

import json
import asyncio
import time
from datetime import datetime, timedelta
from typing import Optional
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import JSONResponse
from loguru import logger

from config.settings import DASHBOARD_HOST, DASHBOARD_PORT, ALPACA_API_KEY, ALPACA_SECRET_KEY
from database.db import get_session
from database.models import Trade, Signal, AccountSnapshot, PoliticianTrade

# Alpaca client for live position data
try:
    from alpaca.trading.client import TradingClient
    alpaca_client = TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=True) if ALPACA_API_KEY else None
except Exception:
    alpaca_client = None

# ─── App Setup ─────────────────────────────────────────────────
DASHBOARD_DIR = Path(__file__).parent
app = FastAPI(title="Trading Bot Dashboard", version="1.0.0")
app.mount("/static", StaticFiles(directory=str(DASHBOARD_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(DASHBOARD_DIR / "templates"))

# WebSocket connections for real-time updates
connected_clients: list[WebSocket] = []

# Bot state (shared with bot process)
bot_state = {
    "status": "stopped",        # running, stopped, paused
    "mode": "paper",
    "uptime_start": None,
    "last_scan": None,
    "total_pnl": 0.0,
    "daily_pnl": 0.0,
    "open_positions": 0,
    "trades_today": 0,
}

alpaca_cache = {
    "positions_list": []
}

@app.on_event("startup")
async def startup_event():
    """Start background tasks on app startup."""
    asyncio.create_task(background_alpaca_sync())

async def background_alpaca_sync():
    """Continuously poll Alpaca in background and broadcast over WS with zero delay."""
    while True:
        if alpaca_client:
            try:
                loop = asyncio.get_event_loop()
                # Run sync HTTP calls in executor to prevent blocking
                account = await loop.run_in_executor(None, alpaca_client.get_account)
                positions = await loop.run_in_executor(None, alpaca_client.get_all_positions)
                
                bot_state["total_pnl"] = round(float(account.equity) - 100000, 2)
                bot_state["daily_pnl"] = round(float(account.equity) - float(account.last_equity), 2)
                bot_state["open_positions"] = len(positions)

                p_list = []
                for p in positions:
                    p_list.append({
                        "id": str(p.asset_id),
                        "symbol": p.symbol,
                        "side": "BUY" if p.side == "long" else "SELL",
                        "entry_price": float(p.avg_entry_price),
                        "quantity": float(p.qty),
                        "stop_loss": 0,
                        "take_profit": 0,
                        "strategy": "—",
                        "broker": "alpaca",
                        "current_price": float(p.current_price),
                        "market_value": float(p.market_value),
                        "unrealized_pnl": float(p.unrealized_pl),
                        "unrealized_pnl_pct": float(p.unrealized_plpc) * 100,
                        "entry_time": None,
                    })
                
                alpaca_cache["positions_list"] = p_list
                
                # Push true live updates via WebSockets instantly
                await broadcast({"type": "status_update", "data": bot_state})
                
            except Exception as e:
                logger.error(f"Alpaca background sync: {e}")
        
        await asyncio.sleep(1.0)  # Safe limit to prevent 429 errors


# ─── Page Routes ───────────────────────────────────────────────

@app.get("/")
async def dashboard_page(request: Request):
    """Serve the main dashboard page."""
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"bot_state": bot_state},
    )


# ─── API Routes ───────────────────────────────────────────────

@app.get("/api/status")
async def get_status():
    """Get current bot status."""
    return bot_state


@app.get("/api/trades")
async def get_trades(limit: int = 50, offset: int = 0):
    """Get trade history including live Alpaca trades."""
    trades_list = []
    alpaca_order_ids = set()

    # Fetch live orders from Alpaca
    if alpaca_client:
        try:
            from alpaca.trading.requests import GetOrdersRequest
            from alpaca.trading.enums import QueryOrderStatus
            
            req = GetOrdersRequest(status=QueryOrderStatus.CLOSED, limit=limit)
            orders = alpaca_client.get_orders(req)
            
            for o in orders:
                if o.filled_qty and float(o.filled_qty) > 0:
                    alpaca_order_ids.add(str(o.id))
                    trades_list.append({
                        "id": str(o.id),
                        "symbol": o.symbol,
                        "side": "BUY" if o.side == "buy" else "SELL",
                        "entry_price": float(o.filled_avg_price) if o.filled_avg_price else 0.0,
                        "exit_price": None,
                        "quantity": float(o.filled_qty),
                        "pnl": 0.0, 
                        "pnl_pct": 0.0,
                        "strategy": "Manual/Alpaca",
                        "broker": "alpaca",
                        "status": "closed",
                        "confidence": 1.0,
                        "reasoning": "Executed via Alpaca",
                        "entry_time": o.filled_at.isoformat() if o.filled_at else (o.created_at.isoformat() if o.created_at else ""),
                        "exit_time": None
                    })
        except Exception as e:
            logger.error(f"Failed to fetch live trades: {e}")

    session = get_session()
    try:
        db_trades = session.query(Trade).order_by(
            Trade.created_at.desc()
        ).offset(offset).limit(limit).all()

        for t in db_trades:
            # Skip if we already got it from live Alpaca data
            if hasattr(t, 'order_id') and t.order_id in alpaca_order_ids:
                continue

            trades_list.append({
                "id": t.id,
                "symbol": t.symbol,
                "side": t.side,
                "entry_price": t.entry_price,
                "exit_price": t.exit_price,
                "quantity": t.quantity,
                "pnl": t.pnl,
                "pnl_pct": t.pnl_pct,
                "strategy": t.strategy_used,
                "broker": t.broker,
                "status": t.status,
                "confidence": t.confidence,
                "reasoning": t.reasoning,
                "entry_time": t.entry_time.isoformat() if t.entry_time else "",
                "exit_time": t.exit_time.isoformat() if t.exit_time else None,
            })
            
        # Sort combined trades by entry time descending
        trades_list.sort(key=lambda x: x["entry_time"] or "", reverse=True)
        return trades_list[:limit]
    finally:
        session.close()


@app.get("/api/positions")
async def get_positions():
    """Get active open positions from memory cache."""
    positions_list = list(alpaca_cache.get("positions_list", []))

    # Also check database for bot-managed positions
    session = get_session()
    try:
        db_positions = session.query(Trade).filter(Trade.status == "open").all()
        db_symbols = {p["symbol"] for p in positions_list}
        for t in db_positions:
            if t.symbol not in db_symbols:
                positions_list.append({
                    "id": t.id,
                    "symbol": t.symbol,
                    "side": t.side,
                    "entry_price": t.entry_price,
                    "quantity": t.quantity,
                    "stop_loss": t.stop_loss,
                    "take_profit": t.take_profit,
                    "strategy": t.strategy_used,
                    "broker": t.broker,
                    "current_price": t.entry_price,
                    "market_value": 0,
                    "unrealized_pnl": 0,
                    "unrealized_pnl_pct": 0,
                    "entry_time": t.entry_time.isoformat() if t.entry_time else None,
                })
    finally:
        session.close()

    return positions_list


@app.get("/api/performance")
async def get_performance():
    """Get performance metrics."""
    session = get_session()
    try:
        all_trades = session.query(Trade).filter(Trade.status == "closed").all()

        if not all_trades:
            return {
                "total_trades": 0, "win_rate": 0, "total_pnl": 0,
                "profit_factor": 0, "avg_win": 0, "avg_loss": 0,
                "strategy_breakdown": {},
            }

        wins = [t for t in all_trades if t.pnl and t.pnl > 0]
        losses = [t for t in all_trades if t.pnl and t.pnl <= 0]

        total_pnl = sum(t.pnl or 0 for t in all_trades)
        win_rate = len(wins) / len(all_trades) if all_trades else 0
        avg_win = sum(t.pnl for t in wins) / len(wins) if wins else 0
        avg_loss = sum(t.pnl for t in losses) / len(losses) if losses else 0
        gross_profit = sum(t.pnl for t in wins) if wins else 0
        gross_loss = abs(sum(t.pnl for t in losses)) if losses else 0.001
        profit_factor = gross_profit / gross_loss

        # Strategy breakdown
        strategies = {}
        for t in all_trades:
            s = t.strategy_used or "unknown"
            if s not in strategies:
                strategies[s] = {"wins": 0, "losses": 0, "pnl": 0, "trades": 0}
            strategies[s]["trades"] += 1
            strategies[s]["pnl"] += t.pnl or 0
            if t.pnl and t.pnl > 0:
                strategies[s]["wins"] += 1
            else:
                strategies[s]["losses"] += 1

        return {
            "total_trades": len(all_trades),
            "win_count": len(wins),
            "loss_count": len(losses),
            "win_rate": round(win_rate, 4),
            "total_pnl": round(total_pnl, 4),
            "profit_factor": round(profit_factor, 4),
            "avg_win": round(avg_win, 4),
            "avg_loss": round(avg_loss, 4),
            "strategy_breakdown": strategies,
        }
    finally:
        session.close()


@app.get("/api/equity-curve")
async def get_equity_curve(days: int = 30):
    """Get equity curve data for charting."""
    session = get_session()
    try:
        cutoff = datetime.utcnow() - timedelta(days=days)
        snapshots = session.query(AccountSnapshot).filter(
            AccountSnapshot.snapshot_time >= cutoff
        ).order_by(AccountSnapshot.snapshot_time).all()

        return [{
            "timestamp": s.snapshot_time.isoformat(),
            "equity": s.total_balance_usd,
            "daily_pnl": s.daily_pnl,
            "drawdown": s.drawdown_pct,
        } for s in snapshots]
    finally:
        session.close()


@app.get("/api/politicians")
async def get_politician_trades(limit: int = 30):
    """Get latest politician trading activity."""
    session = get_session()
    try:
        trades = session.query(PoliticianTrade).order_by(
            PoliticianTrade.scraped_at.desc()
        ).limit(limit).all()

        return [{
            "politician": t.politician_name,
            "party": t.party,
            "chamber": t.chamber,
            "symbol": t.symbol,
            "trade_type": t.trade_type,
            "amount": t.amount_range,
            "disclosure_date": t.disclosure_date.isoformat() if t.disclosure_date else None,
            "source": t.source,
        } for t in trades]
    finally:
        session.close()


@app.get("/api/signals")
async def get_signals(limit: int = 20):
    """Get recent strategy signals."""
    session = get_session()
    try:
        signals = session.query(Signal).order_by(
            Signal.created_at.desc()
        ).limit(limit).all()

        return [{
            "strategy": s.strategy,
            "symbol": s.symbol,
            "action": s.action,
            "confidence": s.confidence,
            "reasoning": s.reasoning,
            "executed": s.was_executed,
            "rejection_reason": s.rejection_reason,
            "time": s.created_at.isoformat() if s.created_at else None,
        } for s in signals]
    finally:
        session.close()


# ─── Bot Control ───────────────────────────────────────────────

@app.post("/api/bot/start")
async def start_bot():
    """Start the trading bot."""
    bot_state["status"] = "running"
    bot_state["uptime_start"] = datetime.utcnow().isoformat()
    await broadcast({"type": "status_update", "data": bot_state})
    return {"status": "running", "message": "Bot started"}


@app.post("/api/bot/stop")
async def stop_bot():
    """Stop the trading bot."""
    bot_state["status"] = "stopped"
    await broadcast({"type": "status_update", "data": bot_state})
    return {"status": "stopped", "message": "Bot stopped"}


@app.post("/api/bot/pause")
async def pause_bot():
    """Pause the trading bot."""
    bot_state["status"] = "paused"
    await broadcast({"type": "status_update", "data": bot_state})
    return {"status": "paused", "message": "Bot paused"}


# ─── WebSocket for Real-time Updates ──────────────────────────

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket endpoint for real-time dashboard updates."""
    await websocket.accept()
    connected_clients.append(websocket)
    logger.info(f"Dashboard client connected ({len(connected_clients)} total)")

    try:
        while True:
            # Keep connection alive and listen for commands
            data = await websocket.receive_text()
            logger.debug(f"WS received: {data}")
    except WebSocketDisconnect:
        connected_clients.remove(websocket)
        logger.info(f"Dashboard client disconnected ({len(connected_clients)} total)")


async def broadcast(message: dict):
    """Broadcast a message to all connected dashboard clients."""
    for client in connected_clients.copy():
        try:
            await client.send_json(message)
        except Exception:
            connected_clients.remove(client)


def update_bot_state(key: str, value):
    """Update bot state and schedule a broadcast."""
    bot_state[key] = value


def run_dashboard():
    """Run the dashboard server."""
    import uvicorn
    logger.info(f"🚀 Dashboard starting at http://{DASHBOARD_HOST}:{DASHBOARD_PORT}")
    uvicorn.run(
        app,
        host=DASHBOARD_HOST,
        port=DASHBOARD_PORT,
        log_level="warning",
    )
