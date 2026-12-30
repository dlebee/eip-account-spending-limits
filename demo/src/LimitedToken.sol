// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.9.0;

interface IAccountSecurity {
    function isCompromised(address account) external view returns (bool);
    function saviorOf(address account) external view returns (address);
}

/// Demo token: enforces a per-account limit on every balance decrease, and uses
/// the protocol's account security contract as registry for the compromised
/// state and the savior. Limits can only be tightened here, to keep it short.
contract LimitedToken {
    IAccountSecurity constant SECURITY = IAccountSecurity(0x0000000000000000000000000000000000005EC5);

    struct Limit {
        uint128 amount;
        uint128 spent;
        uint64 period;
        uint64 updated;
    }

    mapping(address => uint256) public balanceOf;
    mapping(address => mapping(address => uint256)) public allowance;
    mapping(address => Limit) public limitOf;

    event Transfer(address indexed from, address indexed to, uint256 value);
    event Approval(address indexed owner, address indexed spender, uint256 value);

    function mint(address to, uint256 value) external {
        balanceOf[to] += value;
        emit Transfer(address(0), to, value);
    }

    function approve(address spender, uint256 value) external returns (bool) {
        allowance[msg.sender][spender] = value;
        emit Approval(msg.sender, spender, value);
        return true;
    }

    function transfer(address to, uint256 value) external returns (bool) {
        _spend(msg.sender, value);
        _move(msg.sender, to, value);
        return true;
    }

    function transferFrom(address from, address to, uint256 value) external returns (bool) {
        allowance[from][msg.sender] -= value;
        _spend(from, value);
        _move(from, to, value);
        return true;
    }

    function setSpendingLimit(uint128 amount, uint64 period) external {
        Limit storage l = limitOf[msg.sender];
        require(period != 0 && (l.period == 0 || (amount <= l.amount && period >= l.period)), "only tighter");
        limitOf[msg.sender] = Limit(amount, l.spent < amount ? l.spent : amount, period, uint64(block.timestamp));
    }

    function saviorTransfer(address account, address destination, uint256 value) external returns (bool) {
        require(SECURITY.isCompromised(account), "not compromised");
        require(SECURITY.saviorOf(account) == msg.sender, "not the savior");
        _move(account, destination, value);
        return true;
    }

    function _spend(address from, uint256 value) private {
        require(!SECURITY.isCompromised(from), "compromised");
        Limit storage l = limitOf[from];
        if (l.period == 0) return;
        uint256 restored = uint256(l.amount) * (block.timestamp - l.updated) / l.period;
        uint256 spent = l.spent > restored ? l.spent - restored : 0;
        require(spent + value <= l.amount, "limit exceeded");
        (l.spent, l.updated) = (uint128(spent + value), uint64(block.timestamp));
    }

    function _move(address from, address to, uint256 value) private {
        balanceOf[from] -= value;
        balanceOf[to] += value;
        emit Transfer(from, to, value);
    }
}
