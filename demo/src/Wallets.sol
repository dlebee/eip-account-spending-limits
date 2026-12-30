// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.9.0;

/// EIP-7702 delegate with an account-level daily limit, which is how spending
/// policies are enforced today.
contract PolicyWallet {
    uint256 constant DAILY_LIMIT = 1 ether;
    uint256 spent;
    uint256 day;

    function send(address payable to, uint256 value) external {
        require(msg.sender == address(this), "not the owner");
        if (day != block.timestamp / 1 days) (day, spent) = (block.timestamp / 1 days, 0);
        spent += value;
        require(spent <= DAILY_LIMIT, "wallet limit exceeded");
        (bool ok,) = to.call{value: value}("");
        require(ok, "transfer failed");
    }

    receive() external payable {}
}

/// What a thief delegates a stolen account to.
contract Drainer {
    function drain(address payable to, uint256 value) external {
        (bool ok,) = to.call{value: value}("");
        require(ok, "transfer failed");
    }

    receive() external payable {}
}
