// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";

// The three questions a token asks the system account.
interface IAccountSecurity {
    function isCompromised(address account) external view returns (bool);
    // The next two return address(0) when the account has none.
    // A caller is never address(0), so comparing the answer with msg.sender
    // is safe. Never send tokens to the answer without checking it first.
    function saviorOf(address account) external view returns (address);
    function guardianOf(address account) external view returns (address);
}

// An ERC-20 with an optional daily sending limit per account.
// It reuses the savior, the guardian and the "compromised" mark of the
// system account, and keeps everything else in its own storage.
abstract contract ERC20SpendingLimit is ERC20 {
    IAccountSecurity constant SECURITY =
        IAccountSecurity(0x0000000000000000000000000000000000005EC5);

    // The token's own time lock. It is not the one in the system account:
    // the token enforces it, and could choose another length.
    uint64 public constant CHANGE_DELAY = 14 days;

    // The token's own storage: how much each account may send per day.
    // Zero means the account has no token limit.
    mapping(address => uint256) public dailyLimit;

    // A new limit that was asked for, and the time from which it counts.
    struct Waiting { uint256 perDay; uint64 startsAt; }
    mapping(address => Waiting) public waitingLimit;

    // How much was sent today, and which day that is.
    mapping(address => uint256) public spentToday;
    mapping(address => uint256) private _lastDay;

    // OpenZeppelin: transfer() and transferFrom() call _transfer(),
    // and _transfer() calls _update(). So this runs on every transfer.
    // The limit is counted on the account the tokens leave (from),
    // whoever makes the call.
    function _update(address from, address to, uint256 amount) internal virtual override {
        if (from != address(0)) {
            require(!SECURITY.isCompromised(from), "account is compromised");
            uint256 limit = dailyLimit[from];
            if (limit != 0) {
                uint256 today = block.timestamp / 1 days;
                if (_lastDay[from] != today) {     // a new day: start counting again
                    _lastDay[from] = today;
                    spentToday[from] = 0;
                }
                spentToday[from] += amount;
                require(spentToday[from] <= limit, "over the token limit");
            }
        }
        super._update(from, to, amount);
    }

    // Only the savior, and only after the mark. Not held back by the limit.
    function rescue(address account) external {
        require(SECURITY.isCompromised(account), "not compromised");
        require(msg.sender == SECURITY.saviorOf(account), "not the savior");
        super._update(account, msg.sender, balanceOf(account));
    }

    // The owner asks for a new limit. A first limit counts at once.
    // A change is only written down, and waits 14 days.
    function requestLimit(uint256 perDay) external {
        require(perDay != 0, "zero is not allowed");
        require(!SECURITY.isCompromised(msg.sender), "account is compromised");
        if (dailyLimit[msg.sender] == 0) {
            dailyLimit[msg.sender] = perDay;
            return;
        }
        waitingLimit[msg.sender] = Waiting(perDay, uint64(block.timestamp) + CHANGE_DELAY);
    }

    // After the wait, anyone can make the waiting limit count.
    function applyLimit(address account) external {
        Waiting memory w = waitingLimit[account];
        require(w.startsAt != 0 && block.timestamp >= w.startsAt, "still waiting");
        dailyLimit[account] = w.perDay;
        delete waitingLimit[account];
    }

    // The guardian approves exactly this request, so it counts at once.
    function approveLimit(address account, uint256 perDay, uint64 startsAt) external {
        require(msg.sender == SECURITY.guardianOf(account), "not the guardian");
        Waiting memory w = waitingLimit[account];
        require(w.startsAt != 0 && w.startsAt == startsAt && w.perDay == perDay, "not this request");
        dailyLimit[account] = perDay;
        delete waitingLimit[account];
    }

    // The owner or the guardian can lower the limit at once.
    function lowerLimit(address account, uint256 perDay) external {
        require(msg.sender == account || msg.sender == SECURITY.guardianOf(account), "not allowed");
        // Only lower. A higher limit, also from the owner, must go through
        // requestLimit() and wait.
        require(perDay != 0 && perDay < dailyLimit[account], "not lower");
        dailyLimit[account] = perDay;
        delete waitingLimit[account];   // a waiting higher limit is cancelled
    }
}
