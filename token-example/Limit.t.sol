// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;
import {Test} from "forge-std/Test.sol";
import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import {ERC20SpendingLimit} from "../src/ERC20SpendingLimit.sol";

contract MockSecurity {
    mapping(address => bool) public isCompromised;
    mapping(address => address) public saviorOf;
    mapping(address => address) public guardianOf;
    function set(address a, address s, address g) external { saviorOf[a] = s; guardianOf[a] = g; }
    function mark(address a) external { isCompromised[a] = true; }
}
contract Tok is ERC20SpendingLimit {
    constructor() ERC20("Demo", "DEMO") {}
    function mint(address to, uint256 v) external { _mint(to, v); }
}
contract LimitTest is Test {
    address constant SYS = 0x0000000000000000000000000000000000005EC5;
    MockSecurity sec = MockSecurity(SYS);
    Tok t;
    address you = address(0xA1); address guardian = address(0xB2); address savior = address(0xC3);
    address thief = address(0xD4); address app = address(0xE5); address bob = address(0xF6);

    function setUp() public {
        vm.etch(SYS, address(new MockSecurity()).code);
        sec.set(you, savior, guardian);
        t = new Tok(); t.mint(you, 100_000);
        vm.warp(1_800_000_000);
        vm.prank(you); t.requestLimit(1000);
    }
    function test_firstLimitAtOnce() public view { assertEq(t.dailyLimit(you), 1000); }
    function test_noLimitNoCheck() public { t.mint(bob, 5000); vm.prank(bob); t.transfer(you, 5000); }
    function test_transferWithinAndOver() public {
        vm.startPrank(you); t.transfer(bob, 500); t.transfer(bob, 500);
        vm.expectRevert("over the token limit"); t.transfer(bob, 1);
    }
    function test_newDayResets() public {
        vm.prank(you); t.transfer(bob, 1000);
        vm.warp(block.timestamp + 1 days);
        vm.prank(you); t.transfer(bob, 1000);
        assertEq(t.balanceOf(bob), 2000);
    }
    function test_transferFromCountsOnFrom() public {
        vm.prank(you); t.approve(app, type(uint256).max);
        vm.prank(you); t.transfer(bob, 800);
        vm.prank(app); t.transferFrom(you, bob, 200);
        vm.prank(app); vm.expectRevert("over the token limit"); t.transferFrom(you, app, 5000);
    }
    function test_receivingIsNotLimited() public { t.mint(bob, 50_000); vm.prank(bob); t.transfer(you, 50_000); assertEq(t.spentToday(you), 0); }
    function test_raiseWaits() public {
        vm.prank(you); t.requestLimit(5000);
        assertEq(t.dailyLimit(you), 1000);
        vm.expectRevert("still waiting"); t.applyLimit(you);
        vm.warp(block.timestamp + 14 days - 1); vm.expectRevert("still waiting"); t.applyLimit(you);
        vm.warp(block.timestamp + 1); vm.prank(thief); t.applyLimit(you);
        assertEq(t.dailyLimit(you), 5000);
    }
    function test_applyNothingWaiting() public { vm.expectRevert("still waiting"); t.applyLimit(you); }
    function test_guardianApprovesExactRequest() public {
        vm.prank(you); t.requestLimit(5000);
        (uint256 p, uint64 s) = t.waitingLimit(you);
        vm.prank(thief); vm.expectRevert("not the guardian"); t.approveLimit(you, p, s);
        vm.prank(guardian); vm.expectRevert("not this request"); t.approveLimit(you, 9000, s);
        vm.prank(guardian); vm.expectRevert("not this request"); t.approveLimit(you, p, s + 1);
        vm.prank(guardian); t.approveLimit(you, p, s);
        assertEq(t.dailyLimit(you), 5000);
        vm.prank(guardian); vm.expectRevert("not this request"); t.approveLimit(you, p, s); // no reuse
    }
    function test_guardianCannotApproveNothing() public { vm.prank(guardian); vm.expectRevert("not this request"); t.approveLimit(you, 0, 0); }
    function test_lowerAtOnceAndCancels() public {
        vm.prank(you); t.requestLimit(5000);
        vm.prank(guardian); t.lowerLimit(you, 10);
        assertEq(t.dailyLimit(you), 10);
        vm.warp(block.timestamp + 15 days); vm.expectRevert("still waiting"); t.applyLimit(you);
        vm.prank(you); vm.expectRevert("not lower"); t.lowerLimit(you, 10);
        vm.prank(you); vm.expectRevert("not lower"); t.lowerLimit(you, 0);
        vm.prank(thief); vm.expectRevert("not allowed"); t.lowerLimit(you, 1);
        vm.prank(you); t.lowerLimit(you, 5);
    }
    function test_ownerCannotRaiseAtOnce() public { vm.prank(you); vm.expectRevert("not lower"); t.lowerLimit(you, 2000); }
    function test_zeroNotAllowed() public { vm.prank(you); vm.expectRevert("zero is not allowed"); t.requestLimit(0); }
    function test_compromisedBlocksAndSaviorRescues() public {
        vm.prank(you); t.approve(app, type(uint256).max);
        vm.prank(savior); vm.expectRevert("not compromised"); t.rescue(you);
        sec.mark(you);
        vm.prank(you); vm.expectRevert("account is compromised"); t.transfer(thief, 1);
        vm.prank(app); vm.expectRevert("account is compromised"); t.transferFrom(you, thief, 1);
        vm.prank(you); vm.expectRevert("account is compromised"); t.requestLimit(9);
        vm.prank(guardian); vm.expectRevert("not the savior"); t.rescue(you);
        vm.prank(savior); t.rescue(you);
        assertEq(t.balanceOf(savior), 100_000); assertEq(t.balanceOf(you), 0);
    }
    function test_compromisedWithoutTokenLimitIsBlockedToo() public {
        t.mint(bob, 10); sec.set(bob, savior, guardian); sec.mark(bob);
        vm.prank(bob); vm.expectRevert("account is compromised"); t.transfer(thief, 1);
    }
    function test_noGuardianNoSavior() public {
        t.mint(bob, 10_000); vm.prank(bob); t.requestLimit(100); vm.prank(bob); t.requestLimit(900);
        (uint256 p, uint64 s) = t.waitingLimit(bob);
        vm.prank(thief); vm.expectRevert("not the guardian"); t.approveLimit(bob, p, s);
        vm.prank(thief); vm.expectRevert("not allowed"); t.lowerLimit(bob, 1);
        sec.mark(bob);
        vm.prank(thief); vm.expectRevert("not the savior"); t.rescue(bob);
    }
    function testFuzz_neverOverLimitPerDay(uint16[8] memory amts) public {
        uint256 sent;
        for (uint i; i < 8; i++) { vm.prank(you); try t.transfer(bob, amts[i]) { sent += amts[i]; } catch {} }
        assertLe(sent, 1000);
    }
}
