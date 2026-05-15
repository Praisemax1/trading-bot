"""
Indicator Engine - Calculates all trading indicators
"""

import numpy as np
from typing import Dict, List


class IndicatorEngine:
    """Calculates all technical indicators for the trading strategy."""
    
    def __init__(self, config: dict):
        self.config = config
    
    def calculate_all(self, candles: Dict) -> Dict:
        """
        Calculate all indicators from candle data.
        
        Args:
            candles: Dict with 'open', 'high', 'low', 'close', 'volume' lists
        
        Returns:
            Dict with all calculated indicators
        """
        indicators = {
            'close': candles['close'],
            'open': candles['open'],
            'high': candles['high'],
            'low': candles['low'],
        }
        
        # Moving Averages
        indicators['ma_200'] = self.moving_average(candles['close'], 200, method='exponential')
        indicators['ma_48'] = self.moving_average(candles['close'], 48, method='simple')
        indicators['ma_22'] = self.moving_average(self.hlcc(candles), 22, method='exponential')
        indicators['ma_10'] = self.moving_average(candles['close'], 10, method='exponential')
        indicators['ma_55'] = self.moving_average(candles['close'], 55, method='exponential')
        indicators['ma_19'] = self.moving_average(candles['low'], 19, method='simple')
        
        # RSI Indicators
        indicators['rsi_6'] = self.rsi(candles['close'], 6)
        indicators['rsi_1'] = self.rsi(candles['close'], 1)
        
        # MA 5 EMA on RSI 1 (applies exponential MA to RSI values)
        indicators['rsi_1_ma5'] = self.moving_average(indicators['rsi_1'], 5, method='exponential')
        
        # Stochastic Oscillator
        stoch_main, stoch_signal = self.stochastic(
            candles['high'], 
            candles['low'], 
            candles['close'],
            k_period=5,
            d_period=3,
            slowing=1
        )
        indicators['stochastic_main'] = stoch_main
        indicators['stochastic_signal'] = stoch_signal
        
        return indicators
    
    def moving_average(self, data: List[float], period: int, method: str = 'simple') -> List[float]:
        """
        Calculate Moving Average.
        
        Args:
            data: List of prices
            period: MA period
            method: 'simple' or 'exponential'
        
        Returns:
            List of MA values
        """
        if len(data) < period:
            return [np.nan] * len(data)
        
        ma = []
        
        if method == 'simple':
            for i in range(len(data)):
                if i < period - 1:
                    ma.append(np.nan)
                else:
                    ma.append(np.mean(data[i - period + 1:i + 1]))
        
        elif method == 'exponential':
            # EMA calculation
            multiplier = 2.0 / (period + 1)
            
            # Start with SMA for first value
            sma = np.mean(data[:period])
            ema_values = [np.nan] * (period - 1)
            ema_values.append(sma)
            
            # Calculate EMA
            for i in range(period, len(data)):
                ema = data[i] * multiplier + ema_values[-1] * (1 - multiplier)
                ema_values.append(ema)
            
            ma = ema_values
        
        return ma
    
    def hlcc(self, candles: Dict) -> List[float]:
        """
        Calculate HLCC (High+Low+Close+Close)/4
        """
        high = candles['high']
        low = candles['low']
        close = candles['close']
        
        return [(h + l + c + c) / 4.0 for h, l, c in zip(high, low, close)]
    
    def rsi(self, data: List[float], period: int) -> List[float]:
        """
        Calculate Relative Strength Index.
        
        Args:
            data: List of prices
            period: RSI period
        
        Returns:
            List of RSI values (0-100)
        """
        if len(data) < period + 1:
            return [np.nan] * len(data)
        
        rsi_values = [np.nan] * len(data)
        
        # Calculate price changes
        changes = [data[i] - data[i-1] for i in range(1, len(data))]
        
        gains = [max(change, 0) for change in changes]
        losses = [abs(min(change, 0)) for change in changes]
        
        # Calculate first average gains and losses
        avg_gain = np.mean(gains[:period])
        avg_loss = np.mean(losses[:period])
        
        # Calculate RS and RSI
        for i in range(period, len(data)):
            if avg_loss == 0:
                rs = 100 if avg_gain > 0 else 0
            else:
                rs = avg_gain / avg_loss
            
            rsi = 100 - (100 / (1 + rs))
            rsi_values[i] = rsi
            
            # Smooth for next iteration (Wilder's smoothing)
            # Use i-1 because gains/losses arrays are 1 element shorter than data
            avg_gain = (avg_gain * (period - 1) + gains[i-1]) / period
            avg_loss = (avg_loss * (period - 1) + losses[i-1]) / period
        
        return rsi_values
    
    def stochastic(self, high: List[float], low: List[float], close: List[float],
                   k_period: int = 5, d_period: int = 3, slowing: int = 1) -> tuple:
        """
        Calculate Stochastic Oscillator.
        
        Args:
            high: List of high prices
            low: List of low prices
            close: List of close prices
            k_period: %K period
            d_period: %D period (SMA of %K)
            slowing: Slowing period (usually 1)
        
        Returns:
            Tuple of (stochastic_main, stochastic_signal)
        """
        if len(close) < k_period:
            return [np.nan] * len(close), [np.nan] * len(close)
        
        stoch_k = []
        
        # Calculate %K
        for i in range(len(close)):
            if i < k_period - 1:
                stoch_k.append(np.nan)
            else:
                highest_high = max(high[i - k_period + 1:i + 1])
                lowest_low = min(low[i - k_period + 1:i + 1])
                
                if highest_high == lowest_low:
                    k = 50  # Neutral when there's no range
                else:
                    k = ((close[i] - lowest_low) / (highest_high - lowest_low)) * 100
                
                stoch_k.append(k)
        
        # Apply slowing (usually just a simple MA)
        stoch_main = self.moving_average(stoch_k, slowing, method='simple')
        
        # Calculate %D (SMA of %K)
        stoch_signal = self.moving_average(stoch_main, d_period, method='simple')
        
        return stoch_main, stoch_signal
    
    def atr(self, high: List[float], low: List[float], close: List[float], 
            period: int = 14) -> List[float]:
        """
        Calculate Average True Range (for future use if needed).
        """
        if len(close) < period:
            return [np.nan] * len(close)
        
        tr_values = []
        
        for i in range(len(close)):
            if i == 0:
                tr = high[i] - low[i]
            else:
                tr1 = high[i] - low[i]
                tr2 = abs(high[i] - close[i-1])
                tr3 = abs(low[i] - close[i-1])
                tr = max(tr1, tr2, tr3)
            
            tr_values.append(tr)
        
        # Calculate ATR as SMA of TR
        atr_values = self.moving_average(tr_values, period, method='simple')
        
        return atr_values
