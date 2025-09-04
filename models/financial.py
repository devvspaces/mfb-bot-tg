# models/financial.py
from datetime import datetime
from typing import Optional, Dict, Any
import enum

from sqlalchemy import (
    Column, Integer, String, DateTime, Text, 
    ForeignKey, Numeric, Index
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from core.database import Base

class FinancialData(Base):
    """
    Personal financial data for members.
    Used for financial health assessments and recommendations.
    """
    __tablename__ = "financial_data"

    user_id = Column(Integer, ForeignKey("members.user_id"), primary_key=True)
    
    # Income information
    monthly_income = Column(Numeric(12, 2), default=0, comment="Monthly income in local currency")
    assets_income = Column(Numeric(12, 2), default=0, comment="Monthly income from assets")
    other_income = Column(Numeric(12, 2), default=0, comment="Other monthly income sources")
    
    # Expense information
    monthly_expenses = Column(Numeric(12, 2), default=0, comment="Total monthly expenses")
    essential_expenses = Column(Numeric(12, 2), default=0, comment="Essential/fixed expenses")
    discretionary_expenses = Column(Numeric(12, 2), default=0, comment="Discretionary/variable expenses")
    
    # Assets and savings
    assets_value = Column(Numeric(15, 2), default=0, comment="Total value of assets")
    liquid_cash = Column(Numeric(12, 2), default=0, comment="Cash and easily accessible funds")
    savings = Column(Numeric(12, 2), default=0, comment="Total savings amount")
    emergency_fund = Column(Numeric(12, 2), default=0, comment="Emergency fund amount")
    
    # Debt information
    no_interest_debt = Column(Numeric(12, 2), default=0, comment="Debt without interest")
    interest_debt_amount = Column(Numeric(12, 2), default=0, comment="Debt with interest")
    interest_rate = Column(Numeric(5, 4), default=0, comment="Average interest rate on debt")
    
    # Investment information
    investment_portfolio_value = Column(Numeric(15, 2), default=0, comment="Total investment portfolio value")
    monthly_investment = Column(Numeric(10, 2), default=0, comment="Monthly investment amount")
    
    # Financial goals
    financial_goals = Column(JSONB, comment="Financial goals and targets")
    goal_progress = Column(JSONB, comment="Progress tracking for financial goals")
    
    # Risk assessment
    risk_tolerance = Column(String(20), nullable=True, comment="Risk tolerance level (low/medium/high)")
    investment_experience = Column(String(50), nullable=True, comment="Investment experience level")
    
    # Currency and location
    currency = Column(String(10), default="USD", comment="Currency for all amounts")
    country = Column(String(100), nullable=True, comment="Country for context")
    
    # Data quality and completeness
    data_completeness_score = Column(Integer, default=0, comment="Percentage of fields completed")
    last_verified_at = Column(DateTime(timezone=True), nullable=True, comment="When data was last verified")
    verification_method = Column(String(100), nullable=True, comment="How data was verified")
    
    # Additional financial data
    additional_data = Column(JSONB, comment="Additional financial metrics and data")
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationship
    member = relationship("Member", backref="financial_data")

    # Indexes
    __table_args__ = (
        Index("idx_financial_data_income_country", monthly_income, country),
        Index("idx_financial_data_completeness", data_completeness_score),
        Index("idx_financial_data_updated", updated_at),
    )

    def __repr__(self) -> str:
        return f"<FinancialData(user_id={self.user_id}, income={self.monthly_income}, expenses={self.monthly_expenses})>"

    @property
    def total_monthly_income(self) -> Numeric:
        """Calculate total monthly income"""
        return (self.monthly_income or 0) + (self.assets_income or 0) + (self.other_income or 0)

    @property
    def total_monthly_expenses(self) -> Numeric:
        """Calculate total monthly expenses"""
        essential = self.essential_expenses or 0
        discretionary = self.discretionary_expenses or 0
        recorded_total = self.monthly_expenses or 0
        
        # Use the higher of recorded total or sum of categories
        return max(recorded_total, essential + discretionary)

    @property
    def monthly_surplus(self) -> Numeric:
        """Calculate monthly surplus (income - expenses)"""
        return self.total_monthly_income - self.total_monthly_expenses

    @property
    def total_debt(self) -> Numeric:
        """Calculate total debt amount"""
        return (self.no_interest_debt or 0) + (self.interest_debt_amount or 0)

    @property
    def net_worth(self) -> Numeric:
        """Calculate net worth (assets + savings - debt)"""
        total_assets = (self.assets_value or 0) + (self.savings or 0) + (self.liquid_cash or 0)
        return total_assets - self.total_debt

    @property
    def debt_to_income_ratio(self) -> float:
        """Calculate debt-to-income ratio"""
        if not self.total_monthly_income or self.total_monthly_income == 0:
            return 0.0
        
        return float(self.total_debt / (self.total_monthly_income * 12))

    @property
    def savings_rate(self) -> float:
        """Calculate savings rate (savings / income)"""
        if not self.total_monthly_income or self.total_monthly_income == 0:
            return 0.0
        
        return float(self.monthly_surplus / self.total_monthly_income)

    @property
    def emergency_fund_months(self) -> float:
        """Calculate months of expenses covered by emergency fund"""
        if not self.total_monthly_expenses or self.total_monthly_expenses == 0:
            return 0.0
        
        return float((self.emergency_fund or 0) / self.total_monthly_expenses)

    @property
    def financial_health_score(self) -> int:
        """Calculate overall financial health score (0-100)"""
        score = 0
        
        # Positive cash flow (20 points)
        if self.monthly_surplus > 0:
            score += 20
        
        # Emergency fund (20 points)
        emergency_months = self.emergency_fund_months
        if emergency_months >= 6:
            score += 20
        elif emergency_months >= 3:
            score += 15
        elif emergency_months >= 1:
            score += 10
        elif emergency_months > 0:
            score += 5
        
        # Debt management (20 points)
        debt_ratio = self.debt_to_income_ratio
        if debt_ratio == 0:
            score += 20
        elif debt_ratio < 0.2:
            score += 15
        elif debt_ratio < 0.4:
            score += 10
        elif debt_ratio < 0.6:
            score += 5
        
        # Savings rate (20 points)
        savings_rate = self.savings_rate
        if savings_rate >= 0.2:
            score += 20
        elif savings_rate >= 0.15:
            score += 15
        elif savings_rate >= 0.1:
            score += 10
        elif savings_rate > 0:
            score += 5
        
        # Investment activity (20 points)
        if self.investment_portfolio_value and self.investment_portfolio_value > 0:
            score += 10
        if self.monthly_investment and self.monthly_investment > 0:
            score += 10
        
        return min(100, score)

    def update_completeness_score(self) -> None:
        """Update data completeness score based on filled fields"""
        fields = [
            self.monthly_income, self.monthly_expenses, self.assets_value,
            self.savings, self.liquid_cash, self.no_interest_debt,
            self.interest_debt_amount, self.assets_income
        ]
        
        completed_fields = sum(1 for field in fields if field is not None and field > 0)
        self.data_completeness_score = int((completed_fields / len(fields)) * 100)

    def set_financial_goal(self, goal_type: str, target_amount: float, target_date: datetime = None, description: str = None) -> None:
        """Set a financial goal"""
        if not self.financial_goals:
            self.financial_goals = {}
        
        goal_data = {
            "target_amount": target_amount,
            "target_date": target_date.isoformat() if target_date else None,
            "description": description,
            "created_at": datetime.utcnow().isoformat(),
            "progress": 0
        }
        
        self.financial_goals[goal_type] = goal_data

    def update_goal_progress(self, goal_type: str, current_amount: float) -> None:
        """Update progress on a financial goal"""
        if not self.financial_goals or goal_type not in self.financial_goals:
            return
        
        goal = self.financial_goals[goal_type]
        target = goal.get("target_amount", 0)
        
        if target > 0:
            progress = min(100, (current_amount / target) * 100)
            goal["progress"] = progress
            goal["current_amount"] = current_amount
            goal["last_updated"] = datetime.utcnow().isoformat()

    def get_financial_recommendations(self) -> Dict[str, str]:
        """Get personalized financial recommendations"""
        recommendations = {}
        
        # Emergency fund recommendation
        emergency_months = self.emergency_fund_months
        if emergency_months < 3:
            recommendations["emergency_fund"] = "Build an emergency fund covering 3-6 months of expenses"
        elif emergency_months < 6:
            recommendations["emergency_fund"] = "Increase your emergency fund to cover 6 months of expenses"
        
        # Debt management recommendation
        debt_ratio = self.debt_to_income_ratio
        if debt_ratio > 0.4:
            recommendations["debt"] = "Focus on reducing high-interest debt to improve financial health"
        elif debt_ratio > 0.2:
            recommendations["debt"] = "Consider strategies to reduce your debt burden"
        
        # Savings recommendation
        savings_rate = self.savings_rate
        if savings_rate < 0.1:
            recommendations["savings"] = "Try to save at least 10% of your monthly income"
        elif savings_rate < 0.2:
            recommendations["savings"] = "Great job saving! Consider increasing to 20% if possible"
        
        # Investment recommendation
        if not self.investment_portfolio_value or self.investment_portfolio_value == 0:
            if self.monthly_surplus > 0 and emergency_months >= 3:
                recommendations["investment"] = "Consider starting an investment portfolio for long-term growth"
        
        return recommendations