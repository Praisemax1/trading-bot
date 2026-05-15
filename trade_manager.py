"""
Trade Manager - Handles order management and trade execution
"""

import logging
from typing import Dict, Optional


class TradeManager:
    """Manages trade execution and order handling."""
    
    def __init__(self, config: dict, logger: logging.Logger):
        self.config = config
        self.logger = logger
    
    def prepare_sell_order(self, asset: str, entry_price: float, lot_size: float) -> Dict:
        """
        Prepare a SELL order with SL and TP.
        
        Args:
            asset: Symbol to trade
            entry_price: Entry price (bid for sells)
            lot_size: Position size
        
        Returns:
            Order request dictionary
        """
        sl_points = self.config['trading']['stop_loss_points']
        tp_points = self.config['trading']['take_profit_points']
        
        sl_price = entry_price + sl_points  # Above entry for sell
        tp_price = entry_price - tp_points  # Below entry for sell
        
        return {
            'symbol': asset,
            'entry_price': entry_price,
            'sl_price': sl_price,
            'tp_price': tp_price,
            'lot_size': lot_size,
            'direction': 'SELL',
            'sl_points': sl_points,
            'tp_points': tp_points,
        }
    
    def prepare_buy_order(self, asset: str, entry_price: float, lot_size: float) -> Dict:
        """
        Prepare a BUY order with SL and TP.
        
        Args:
            asset: Symbol to trade
            entry_price: Entry price (ask for buys)
            lot_size: Position size
        
        Returns:
            Order request dictionary
        """
        sl_points = self.config['trading']['stop_loss_points']
        tp_points = self.config['trading']['take_profit_points']
        
        sl_price = entry_price - sl_points  # Below entry for buy
        tp_price = entry_price + tp_points  # Above entry for buy
        
        return {
            'symbol': asset,
            'entry_price': entry_price,
            'sl_price': sl_price,
            'tp_price': tp_price,
            'lot_size': lot_size,
            'direction': 'BUY',
            'sl_points': sl_points,
            'tp_points': tp_points,
        }
    
    def calculate_pnl_percentage(self, entry_price: float, exit_price: float, 
                                direction: str) -> float:
        """
        Calculate P&L as percentage.
        
        Args:
            entry_price: Entry price
            exit_price: Exit price
            direction: 'BUY' or 'SELL'
        
        Returns:
            P&L percentage
        """
        if direction == 'BUY':
            return ((exit_price - entry_price) / entry_price) * 100
        else:  # SELL
            return ((entry_price - exit_price) / entry_price) * 100
    
    def should_exit_on_timeout(self, elapsed_minutes: float, current_pnl: float) -> bool:
        """
        Determine if trade should exit on 30-minute timeout.
        
        Rules:
        - If elapsed >= 30 minutes AND P&L >= $1: EXIT with profit
        - If elapsed >= 30 minutes AND P&L < $1: EXIT at market
        
        Args:
            elapsed_minutes: Minutes since entry
            current_pnl: Current P&L in dollars
        
        Returns:
            True if should exit, False otherwise
        """
        if elapsed_minutes < 30:
            return False
        
        # After 30 minutes, always exit
        return True
    
    def validate_entry_conditions(self, indicators: Dict, direction: str) -> bool:
        """
        Validate that all entry conditions are met.
        
        SELL: RSI 6 >= 85 AND MA 5 on RSI 1 >= 90 AND Stochastic >= 90
        BUY: RSI 6 <= 5 AND MA 5 on RSI 1 <= 20 AND Stochastic <= 10
        
        Args:
            indicators: Dictionary of current indicator values
            direction: 'BUY' or 'SELL'
        
        Returns:
            True if all conditions met, False otherwise
        """
        try:
            rsi_6 = indicators.get('rsi_6')
            rsi_1_ma5 = indicators.get('rsi_1_ma5')
            stoch = indicators.get('stochastic_main')
            
            if None in [rsi_6, rsi_1_ma5, stoch]:
                return False
            
            if direction == 'SELL':
                return rsi_6 >= 85 and rsi_1_ma5 >= 90 and stoch >= 90
            
            elif direction == 'BUY':
                return rsi_6 <= 5 and rsi_1_ma5 <= 20 and stoch <= 10
            
            return False
        
        except (KeyError, TypeError):
            return False
    
    def get_trade_status_string(self, trade_info: Dict, current_price: float, 
                               current_pnl: float) -> str:
        """
        Generate a human-readable trade status string.
        
        Args:
            trade_info: Trade information dictionary
            current_price: Current market price
            current_pnl: Current P&L in dollars
        
        Returns:
            Status string
        """
        direction = trade_info['direction']
        entry = trade_info['entry_price']
        lot = trade_info['lot_size']
        
        points = abs(current_price - entry)
        
        return (
            f"{direction} | Entry: {entry:.4f} | Current: {current_price:.4f} | "
            f"Points: {points:.1f} | P&L: ${current_pnl:.2f} | Lot: {lot:.4f}"
        )
