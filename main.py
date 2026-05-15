"""
Volatility 75 / Boom 500 / Crash 500 Trading Bot
Professional Automated Trading System for Deriv MT5
"""

import time
import logging
import yaml
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional
import MetaTrader5 as mt5

from indicators import IndicatorEngine
from trade_manager import TradeManager
from risk_manager import RiskManager
from logger import setup_logging

class TradingBot:
    def __init__(self, config_path: str = "config.yaml"):
        """Initialize the trading bot with configuration."""
        self.config = self._load_config(config_path)
        self.logger = setup_logging()
        
        # Initialize MT5 connection
        if not mt5.initialize():
            self.logger.error(f"MT5 initialization failed: {mt5.last_error()}")
            raise RuntimeError("Failed to initialize MT5")
        
        self.logger.info("MT5 initialized successfully")
        
        # Initialize components
        self.indicator_engine = IndicatorEngine(self.config)
        self.trade_manager = TradeManager(self.config, self.logger)
        self.risk_manager = RiskManager(self.config, self.logger)
        
        # Trading state
        self.active_trades = {}  # {asset: trade_info}
        self.asset_cooldown = {}  # {asset: cooldown_end_time}
        self.daily_stats = self._init_daily_stats()
        self.last_reset_date = datetime.now().date()
        
        # Account tracking
        self.initial_equity = self._get_account_equity()
        self.daily_start_equity = self.initial_equity
        
        self.logger.info(f"Bot initialized. Starting equity: ${self.initial_equity:.2f}")
    
    def _load_config(self, config_path: str) -> dict:
        """Load configuration from YAML file."""
        with open(config_path, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f)
    
    def _init_daily_stats(self) -> dict:
        """Initialize daily statistics tracking."""
        return {
            'trades_opened': 0,
            'trades_closed': 0,
            'wins': 0,
            'losses': 0,
            'total_profit': 0.0,
            'total_loss': 0.0,
            'gross_pnl': 0.0
        }
    
    def _get_account_equity(self) -> float:
        """Get current account equity from MT5."""
        account_info = mt5.account_info()
        if account_info is None:
            self.logger.error("Failed to retrieve account info")
            return 0.0
        return account_info.equity
    
    def _check_daily_reset(self):
        """Reset daily stats if new day detected."""
        current_date = datetime.now().date()
        if current_date != self.last_reset_date:
            self.logger.info(f"New trading day detected. Resetting daily stats.")
            self.daily_stats = self._init_daily_stats()
            self.daily_start_equity = self._get_account_equity()
            self.last_reset_date = current_date
    
    def _check_daily_limits(self) -> Tuple[bool, str]:
        """Check if daily profit/loss limits have been reached."""
        current_equity = self._get_account_equity()
        daily_pnl = current_equity - self.daily_start_equity
        daily_pnl_percent = (daily_pnl / self.daily_start_equity) * 100
        
        max_loss_percent = self.config['risk_management']['daily_loss_limit']
        max_profit_percent = self.config['risk_management']['daily_profit_limit']
        
        if daily_pnl_percent <= -max_loss_percent:
            return False, f"Daily loss limit reached: {daily_pnl_percent:.2f}%"
        
        if daily_pnl_percent >= max_profit_percent:
            return False, f"Daily profit limit reached: {daily_pnl_percent:.2f}%"
        
        return True, "Daily limits OK"
    
    def _check_asset_cooldown(self, asset: str) -> bool:
        """Check if asset is in cooldown period after a loss."""
        if asset not in self.asset_cooldown:
            return True
        
        if datetime.now() >= self.asset_cooldown[asset]:
            del self.asset_cooldown[asset]
            self.logger.info(f"{asset}: Cooldown period ended, resuming trading")
            return True
        
        time_remaining = (self.asset_cooldown[asset] - datetime.now()).total_seconds() / 60
        self.logger.debug(f"{asset}: In cooldown for {time_remaining:.1f} more minutes")
        return False
    
    def _set_asset_cooldown(self, asset: str):
        """Set 1-hour cooldown after a losing trade."""
        cooldown_end = datetime.now() + timedelta(hours=1)
        self.asset_cooldown[asset] = cooldown_end
        self.logger.warning(f"{asset}: Cooldown activated until {cooldown_end.strftime('%H:%M:%S')}")
    
    def run(self):
        """Main bot loop - continuous trading."""
        self.logger.info("=" * 80)
        self.logger.info("TRADING BOT STARTED")
        self.logger.info("=" * 80)
        
        try:
            while True:
                # Daily reset check
                self._check_daily_reset()
                
                # Check daily limits
                can_trade, limit_msg = self._check_daily_limits()
                if not can_trade:
                    self.logger.warning(f"TRADING HALTED: {limit_msg}")
                    time.sleep(60)
                    continue
                
                # Process each asset
                for asset in self.config['trading']['assets']:
                    try:
                        self._process_asset(asset)
                    except Exception as e:
                        self.logger.error(f"{asset}: Error in process_asset - {str(e)}", exc_info=True)
                
                # Check and manage existing trades
                self._check_active_trades()
                
                # Log bot status
                self._log_bot_status()
                
                # Sleep before next iteration
                time.sleep(self.config['bot']['loop_interval'])
        
        except KeyboardInterrupt:
            self.logger.info("Bot stopped by user")
            self._shutdown()
        except Exception as e:
            self.logger.critical(f"Critical bot error: {str(e)}", exc_info=True)
            self._shutdown()
    
    def _process_asset(self, asset: str):
        """Process trading signals for a single asset."""
        
        # Check if asset is in cooldown
        if not self._check_asset_cooldown(asset):
            return
        
        # Get asset config
        asset_config = self.config['trading']['assets'][asset]
        
        # Fetch candle data
        h1_candles = self._get_candles(asset, 'H1', asset_config['h1_bars'])
        m5_candles = self._get_candles(asset, 'M5', asset_config['m5_bars'])
        
        if h1_candles is None or m5_candles is None:
            self.logger.warning(f"{asset}: Failed to fetch candle data")
            return
        
        # Calculate indicators
        h1_indicators = self.indicator_engine.calculate_all(h1_candles)
        m5_indicators = self.indicator_engine.calculate_all(m5_candles)
        
        # Determine trend (H1 using MA 48)
        trend = self._determine_trend(h1_indicators)
        if trend == "NEUTRAL":
            self.logger.debug(f"{asset}: No clear trend (MA 48), skipping")
            return
        
        # Check entry signals (M5)
        signal = self._check_entry_signal(asset, trend, m5_indicators)
        
        if signal and asset not in self.active_trades:
            self._open_trade(asset, signal, m5_indicators)
    
    def _get_candles(self, asset: str, timeframe: str, num_bars: int) -> Optional[Dict]:
        """Fetch candle data from MT5."""
        try:
            # Convert timeframe string to MT5 constant
            tf_map = {'H1': mt5.TIMEFRAME_H1, 'M5': mt5.TIMEFRAME_M5}
            tf = tf_map.get(timeframe)
            
            if tf is None:
                self.logger.error(f"Invalid timeframe: {timeframe}")
                return None
            
            rates = mt5.copy_rates_from_pos(asset, tf, 0, num_bars)
            
            if rates is None:
                self.logger.warning(f"{asset} {timeframe}: Failed to fetch rates - {mt5.last_error()}")
                return None
            
            return {
                'open': [r[1] for r in rates],
                'high': [r[2] for r in rates],
                'low': [r[3] for r in rates],
                'close': [r[4] for r in rates],
                'volume': [r[5] for r in rates],
                'time': [r[0] for r in rates]
            }
        
        except Exception as e:
            self.logger.error(f"{asset} {timeframe}: Exception in _get_candles - {str(e)}")
            return None
    
    def _determine_trend(self, indicators: Dict) -> str:
        """
        Determine major trend using MA 48 (H1).
        Returns: "BUY", "SELL", or "NEUTRAL"
        """
        if 'ma_48' not in indicators or len(indicators['ma_48']) == 0:
            return "NEUTRAL"
        
        ma_48_current = indicators['ma_48'][-1]
        close_current = indicators['close'][-1]
        
        # MA 48 above price = SELL bias, below price = BUY bias
        if ma_48_current > close_current:
            return "SELL"
        elif ma_48_current < close_current:
            return "BUY"
        else:
            return "NEUTRAL"
    
    def _check_entry_signal(self, asset: str, trend: str, indicators: Dict) -> Optional[str]:
        """
        Check entry signals on M5 timeframe.
        
        SELL: RSI 6 >= 85 AND MA 5 on RSI 1 >= 90 AND Stochastic >= 90
        BUY: RSI 6 <= 5 AND MA 5 on RSI 1 <= 20 AND Stochastic <= 10
        """
        try:
            rsi_6 = indicators['rsi_6'][-1]
            rsi_1_ma5 = indicators['rsi_1_ma5'][-1]
            stoch = indicators['stochastic_main'][-1]
            
            # SELL Signal
            if trend == "SELL":
                if rsi_6 >= 85 and rsi_1_ma5 >= 90 and stoch >= 90:
                    self.logger.info(f"{asset}: SELL signal detected (RSI6:{rsi_6:.1f}, MA5RSI1:{rsi_1_ma5:.1f}, Stoch:{stoch:.1f})")
                    return "SELL"
            
            # BUY Signal
            elif trend == "BUY":
                if rsi_6 <= 5 and rsi_1_ma5 <= 20 and stoch <= 10:
                    self.logger.info(f"{asset}: BUY signal detected (RSI6:{rsi_6:.1f}, MA5RSI1:{rsi_1_ma5:.1f}, Stoch:{stoch:.1f})")
                    return "BUY"
            
            return None
        
        except (KeyError, IndexError) as e:
            self.logger.warning(f"{asset}: Missing indicator data - {str(e)}")
            return None
    
    def _open_trade(self, asset: str, signal: str, indicators: Dict):
        """Open a new trade."""
        try:
            current_equity = self._get_account_equity()
            
            # Calculate lot size
            lot_size = self.risk_manager.calculate_lot_size(asset, current_equity)
            
            # Get current price
            ticker = mt5.symbol_info_tick(asset)
            if ticker is None:
                self.logger.error(f"{asset}: Failed to get ticker info")
                return
            
            # Get asset-specific SL/TP (V75 has 300/900, others have 15/45)
            asset_config = self.config['trading']['assets'][asset]
            sl_points = asset_config.get('stop_loss_points', 15)
            tp_points = asset_config.get('take_profit_points', 45)
            
            # Determine entry price and SL/TP
            if signal == "SELL":
                entry_price = ticker.bid
                sl_price = entry_price + sl_points
                tp_price = entry_price - tp_points
                order_type = mt5.ORDER_TYPE_SELL
            else:  # BUY
                entry_price = ticker.ask
                sl_price = entry_price - sl_points
                tp_price = entry_price + tp_points
                order_type = mt5.ORDER_TYPE_BUY
            
            # Send order
            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": asset,
                "volume": lot_size,
                "type": order_type,
                "price": entry_price,
                "sl": sl_price,
                "tp": tp_price,
                "comment": f"Bot {signal}",
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": mt5.ORDER_FILLING_IOC,
            }
            
            result = mt5.order_send(request)
            
            if result is None or result.retcode != mt5.TRADE_RETCODE_DONE:
                self.logger.error(f"{asset}: Order failed - {result}")
                return
            
            # Track trade
            self.active_trades[asset] = {
                'ticket': result.order,
                'signal': signal,
                'entry_price': entry_price,
                'lot_size': lot_size,
                'sl': sl_price,
                'tp': tp_price,
                'entry_time': datetime.now(),
                'entry_equity': current_equity
            }
            
            self.daily_stats['trades_opened'] += 1
            
            self.logger.info(
                f"{asset}: Trade OPENED - {signal} | Lot: {lot_size} | "
                f"Entry: {entry_price:.4f} | SL: {sl_price:.4f} | TP: {tp_price:.4f}"
            )
        
        except Exception as e:
            self.logger.error(f"{asset}: Error in _open_trade - {str(e)}", exc_info=True)
    
    def _check_active_trades(self):
        """Check and manage all active trades."""
        assets_to_close = []
        
        for asset, trade_info in self.active_trades.items():
            try:
                # Get current price
                ticker = mt5.symbol_info_tick(asset)
                if ticker is None:
                    continue
                
                current_price = ticker.bid if trade_info['signal'] == "SELL" else ticker.ask
                
                # Check if trade hit TP or SL
                if self._check_trade_exit(asset, trade_info, current_price):
                    assets_to_close.append(asset)
                    continue
                
                # Check 30-minute timeout with $1 minimum profit
                if self._check_timeout_exit(asset, trade_info, current_price):
                    assets_to_close.append(asset)
                    continue
            
            except Exception as e:
                self.logger.error(f"{asset}: Error checking trade - {str(e)}")
        
        # Close trades
        for asset in assets_to_close:
            self._close_trade(asset, assets_to_close)
    
    def _check_trade_exit(self, asset: str, trade_info: Dict, current_price: float) -> bool:
        """Check if trade should exit based on SL/TP."""
        signal = trade_info['signal']
        sl = trade_info['sl']
        tp = trade_info['tp']
        
        # SELL: SL is above entry, TP is below
        if signal == "SELL":
            if current_price >= sl:
                self.logger.info(f"{asset}: SELL trade hit STOP LOSS at {current_price:.4f}")
                return True
            if current_price <= tp:
                self.logger.info(f"{asset}: SELL trade hit TAKE PROFIT at {current_price:.4f}")
                return True
        
        # BUY: SL is below entry, TP is above
        else:
            if current_price <= sl:
                self.logger.info(f"{asset}: BUY trade hit STOP LOSS at {current_price:.4f}")
                return True
            if current_price >= tp:
                self.logger.info(f"{asset}: BUY trade hit TAKE PROFIT at {current_price:.4f}")
                return True
        
        return False
    
    def _check_timeout_exit(self, asset: str, trade_info: Dict, current_price: float) -> bool:
        """Check if 30-minute timeout reached and if $1 profit exists."""
        elapsed_time = (datetime.now() - trade_info['entry_time']).total_seconds() / 60
        
        if elapsed_time < 30:
            return False
        
        # Calculate P&L
        pnl = self._calculate_pnl(
            trade_info['signal'],
            trade_info['entry_price'],
            current_price,
            trade_info['lot_size']
        )
        
        # If profit >= $1, close
        if pnl >= 1.0:
            self.logger.info(
                f"{asset}: 30-min timeout with ${pnl:.2f} profit. Closing trade at {current_price:.4f}"
            )
            return True
        
        # If still loss after 30 min, close at market
        self.logger.info(
            f"{asset}: 30-min timeout reached with ${pnl:.2f} P&L. Closing at market {current_price:.4f}"
        )
        return True
    
    def _calculate_pnl(self, signal: str, entry: float, current: float, lot_size: float) -> float:
        """Calculate profit/loss for a trade."""
        points_move = abs(current - entry)
        
        # Determine pip value per lot for this asset
        # This will be expanded with asset-specific values
        if lot_size >= 0.2:
            # Boom/Crash: 0.2 lot = $0.20 per point
            pnl = points_move * (lot_size / 0.2) * 0.20
        else:
            # Volatility 75: 0.01 lot = $0.01 per point
            pnl = points_move * (lot_size / 0.01) * 0.01
        
        if signal == "SELL":
            pnl = pnl if current < entry else -pnl
        else:  # BUY
            pnl = pnl if current > entry else -pnl
        
        return pnl
    
    def _close_trade(self, asset: str, assets_to_close: List[str]):
        """Close a trade and update stats."""
        try:
            trade_info = self.active_trades[asset]
            
            # Get current price for exit
            ticker = mt5.symbol_info_tick(asset)
            if ticker is None:
                return
            
            exit_price = ticker.bid if trade_info['signal'] == "SELL" else ticker.ask
            
            # Calculate P&L
            pnl = self._calculate_pnl(
                trade_info['signal'],
                trade_info['entry_price'],
                exit_price,
                trade_info['lot_size']
            )
            
            # Send closing order
            position_id = mt5.positions_get(symbol=asset)
            if position_id:
                close_order_type = mt5.ORDER_TYPE_BUY if trade_info['signal'] == "SELL" else mt5.ORDER_TYPE_SELL
                
                request = {
                    "action": mt5.TRADE_ACTION_DEAL,
                    "symbol": asset,
                    "volume": trade_info['lot_size'],
                    "type": close_order_type,
                    "price": exit_price,
                    "position": position_id[0].ticket,
                    "comment": "Bot close",
                    "type_time": mt5.ORDER_TIME_GTC,
                    "type_filling": mt5.ORDER_FILLING_IOC,
                }
                
                result = mt5.order_send(request)
                
                if result and result.retcode == mt5.TRADE_RETCODE_DONE:
                    self.logger.info(
                        f"{asset}: Trade CLOSED - P&L: ${pnl:.2f} | Exit: {exit_price:.4f}"
                    )
                    
                    # Update stats
                    self.daily_stats['trades_closed'] += 1
                    if pnl >= 0:
                        self.daily_stats['wins'] += 1
                        self.daily_stats['total_profit'] += pnl
                    else:
                        self.daily_stats['losses'] += 1
                        self.daily_stats['total_loss'] += abs(pnl)
                        self._set_asset_cooldown(asset)
                    
                    self.daily_stats['gross_pnl'] += pnl
            
            # Remove from active trades
            del self.active_trades[asset]
        
        except Exception as e:
            self.logger.error(f"{asset}: Error closing trade - {str(e)}", exc_info=True)
    
    def _log_bot_status(self):
        """Log current bot status."""
        current_equity = self._get_account_equity()
        equity_change = current_equity - self.daily_start_equity
        equity_change_percent = (equity_change / self.daily_start_equity) * 100
        
        status = (
            f"EQUITY: ${current_equity:.2f} | DAILY P&L: ${equity_change:.2f} ({equity_change_percent:.2f}%) | "
            f"OPEN TRADES: {len(self.active_trades)} | "
            f"W/L: {self.daily_stats['wins']}/{self.daily_stats['losses']} | "
            f"Gross P&L: ${self.daily_stats['gross_pnl']:.2f}"
        )
        self.logger.info(status)
    
    def _shutdown(self):
        """Gracefully shutdown the bot."""
        self.logger.info("=" * 80)
        self.logger.info("SHUTTING DOWN BOT")
        self.logger.info("=" * 80)
        
        # Close any open positions
        if self.active_trades:
            self.logger.warning(f"Closing {len(self.active_trades)} open trades...")
            for asset in list(self.active_trades.keys()):
                self._close_trade(asset, [])
        
        # Final stats
        self._log_bot_status()
        
        # Shutdown MT5
        mt5.shutdown()
        self.logger.info("Bot shutdown complete")


if __name__ == "__main__":
    try:
        bot = TradingBot("config.yaml")
        bot.run()
    except Exception as e:
        print(f"Fatal error: {str(e)}")
