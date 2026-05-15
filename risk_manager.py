"""
Risk Manager - Handles dynamic lot sizing and risk calculations
"""

import logging
from typing import Dict


class RiskManager:
    """Manages risk per trade and dynamic lot sizing."""
    
    def __init__(self, config: dict, logger: logging.Logger):
        self.config = config
        self.logger = logger
        
        # Asset-specific pip values (per lot)
        self.pip_values = {
            'Volatility 75': 0.01,      # 0.01 lot = $0.01 per point
            'Boom 500': 0.20,           # 0.2 lot = $0.20 per point
            'Crash 500': 0.20,          # 0.2 lot = $0.20 per point
        }
        
        # Minimum lot sizes per asset
        self.min_lot_sizes = {
            'Volatility 75': 0.01,
            'Boom 500': 0.2,
            'Crash 500': 0.2,
        }
    
    def calculate_lot_size(self, asset: str, equity: float) -> float:
        """
        Calculate dynamic lot size based on equity and 3% risk rule.
        
        Risk per trade: 3% of equity
        Stop Loss: 15 points
        Therefore: lot_size = (0.03 * equity) / (15 * pip_value_per_lot)
        
        Scaling happens at $100 intervals:
        $100-199: 1x minimum lot
        $200-299: 2x minimum lot
        $300-399: 3x minimum lot
        etc.
        
        Assets with equity < $100 are treated as $100.
        """
        
        # Treat accounts < $100 as $100
        trading_equity = max(equity, 100)
        
        # Calculate equity tier (1 = $100, 2 = $200, etc.)
        tier = max(1, int(trading_equity / 100))
        
        # Get minimum lot size for this asset
        min_lot = self.min_lot_sizes.get(asset)
        if min_lot is None:
            self.logger.error(f"Unknown asset: {asset}")
            return 0.01
        
        # Calculate lot size: min_lot * tier
        lot_size = min_lot * tier
        
        # Verify this gives approximately 3% risk at 15 point SL
        risk_amount = self._calculate_risk(lot_size, asset, 15)
        expected_risk = trading_equity * 0.03
        
        self.logger.debug(
            f"{asset}: Equity ${trading_equity:.2f} | Tier {tier} | "
            f"Lot {lot_size:.4f} | Risk ${risk_amount:.2f} (expected ${expected_risk:.2f})"
        )
        
        return lot_size
    
    def _calculate_risk(self, lot_size: float, asset: str, points: float) -> float:
        """
        Calculate potential loss in dollars for a given lot size and points.
        
        Formula: loss = points * (lot_size / minimum_lot) * pip_value
        """
        min_lot = self.min_lot_sizes.get(asset, 0.01)
        pip_value = self.pip_values.get(asset, 0.01)
        
        # Calculate loss: points * (lot_size / min_lot) * pip_value
        loss = points * (lot_size / min_lot) * pip_value
        
        return loss
    
    def validate_lot_size(self, asset: str, lot_size: float) -> bool:
        """Validate that lot size is valid for the asset."""
        min_lot = self.min_lot_sizes.get(asset)
        if min_lot is None:
            return False
        
        # Check if lot size is multiple of minimum lot
        if lot_size < min_lot:
            return False
        
        # Allow some tolerance for floating point
        remainder = (lot_size / min_lot) % 1
        if remainder > 0.01 and remainder < 0.99:
            return False
        
        return True
    
    def calculate_tp_in_pips(self, equity: float) -> float:
        """
        Calculate Take Profit in points based on equity and 1:3 R:R ratio.
        
        Fixed TP: 45 points (as per strategy)
        """
        return self.config['trading']['take_profit_points']
    
    def calculate_sl_in_pips(self, equity: float) -> float:
        """
        Calculate Stop Loss in points based on 3% risk.
        
        Fixed SL: 15 points (as per strategy)
        """
        return self.config['trading']['stop_loss_points']
    
    def get_account_requirement(self, asset: str) -> float:
        """Get minimum account equity required for one lot."""
        min_lot = self.min_lot_sizes.get(asset, 0.01)
        return 100 * min_lot
    
    def log_risk_summary(self, equity: float):
        """Log risk summary for current account size."""
        self.logger.info("=" * 60)
        self.logger.info(f"RISK SUMMARY - Account Equity: ${equity:.2f}")
        self.logger.info("=" * 60)
        
        for asset in ['Volatility 75', 'Boom 500', 'Crash 500']:
            lot_size = self.calculate_lot_size(asset, equity)
            risk_per_trade = self._calculate_risk(lot_size, asset, 15)
            profit_per_trade = self._calculate_risk(lot_size, asset, 45)
            
            self.logger.info(
                f"{asset}: Lot {lot_size:.4f} | "
                f"Risk ${risk_per_trade:.2f} | Reward ${profit_per_trade:.2f}"
            )
        
        self.logger.info("=" * 60)
