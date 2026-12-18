# Changelog

## [0.6.0](https://github.com/Braveheart-Chess/braveheart-lichess-bot/compare/v0.5.0...v0.6.0) (2026-12-18)


### Features

* **deploy:** watch a new bot for ten minutes in production ([#51](https://github.com/Braveheart-Chess/braveheart-lichess-bot/issues/51)) ([e962087](https://github.com/Braveheart-Chess/braveheart-lichess-bot/commit/e96208776e0f03bbc942f9d99112fcab2eb3ea48))


### Bug Fixes

* **deploy:** release through core v0.41.1, which waits longer for beacon ([#53](https://github.com/Braveheart-Chess/braveheart-lichess-bot/issues/53)) ([7a6d51d](https://github.com/Braveheart-Chess/braveheart-lichess-bot/commit/7a6d51d888f9734b7c541c92c80ae26b209154b4))

## [0.5.0](https://github.com/Braveheart-Chess/braveheart-lichess-bot/compare/v0.4.0...v0.5.0) (2026-12-15)


### Features

* **deploy:** name the image check in a label and drop the smoke script ([#46](https://github.com/Braveheart-Chess/braveheart-lichess-bot/issues/46)) ([cff0bfd](https://github.com/Braveheart-Chess/braveheart-lichess-bot/commit/cff0bfde0e8ce98174b7ee573506d263a9239c1b))
* **deploy:** write out the release pipeline and follow each release through it ([#50](https://github.com/Braveheart-Chess/braveheart-lichess-bot/issues/50)) ([12697c5](https://github.com/Braveheart-Chess/braveheart-lichess-bot/commit/12697c59e172b8684e738f502c876cd1e7fe633d))

## [0.4.0](https://github.com/Braveheart-Chess/braveheart-lichess-bot/compare/v0.3.0...v0.4.0) (2026-12-13)


### ⚠ BREAKING CHANGES

* **deploy:** move the bot release request into .jaws

### Features

* **deploy:** move the bot release request into .jaws ([20d0a10](https://github.com/Braveheart-Chess/braveheart-lichess-bot/commit/20d0a10c0df3a62252b761b6e07e1f3377870711))

## [0.3.0](https://github.com/Braveheart-Chess/braveheart-lichess-bot/compare/v0.2.3...v0.3.0) (2026-12-12)


### ⚠ BREAKING CHANGES

* **deploy:** verify production archive access without a live game

### Features

* **deploy:** add an offline beacon development candidate ([d41128c](https://github.com/Braveheart-Chess/braveheart-lichess-bot/commit/d41128c33863c063081d7ed2600060eea68eadfa))
* **deploy:** declare the platform release operation ([#37](https://github.com/Braveheart-Chess/braveheart-lichess-bot/issues/37)) ([81e3647](https://github.com/Braveheart-Chess/braveheart-lichess-bot/commit/81e3647595e71392fcecb3af461b0f580f1e6afc))


### Bug Fixes

* **deploy:** verify production archive access without a live game ([b459eff](https://github.com/Braveheart-Chess/braveheart-lichess-bot/commit/b459eff25d34d0a838697f2dcbc2d0a9ff2f8cd3))

## [0.2.3](https://github.com/Braveheart-Chess/braveheart-lichess-bot/compare/v0.2.2...v0.2.3) (2026-11-30)


### Documentation

* **repo:** name JWall Engineering LLC as the copyright holder ([#27](https://github.com/Braveheart-Chess/braveheart-lichess-bot/issues/27)) ([1d89bfa](https://github.com/Braveheart-Chess/braveheart-lichess-bot/commit/1d89bfa8ac3875df3d43c4991a439c1505f55ab0))

## [0.2.2](https://github.com/Braveheart-Chess/braveheart-lichess-bot/compare/v0.2.1...v0.2.2) (2026-11-29)


### Bug Fixes

* **repo:** let dependabot's capitalised bump titles pass ([#23](https://github.com/Braveheart-Chess/braveheart-lichess-bot/issues/23)) ([26c5a8f](https://github.com/Braveheart-Chess/braveheart-lichess-bot/commit/26c5a8fe33910b1d661c82e1dfdbd57a4bd269ed))

## [0.2.1](https://github.com/Braveheart-Chess/braveheart-lichess-bot/compare/v0.2.0...v0.2.1) (2026-11-18)


### Documentation

* open the readme with the organisation banner ([#12](https://github.com/Braveheart-Chess/braveheart-lichess-bot/issues/12)) ([62ea833](https://github.com/Braveheart-Chess/braveheart-lichess-bot/commit/62ea833cc939902d5f1b4119ea95892efbbe2c22))

## [0.2.0](https://github.com/Braveheart-Chess/braveheart-lichess-bot/compare/v0.1.0...v0.2.0) (2026-11-16)


### Features

* run the bot from 08:00 to 20:00 UTC every day ([#10](https://github.com/Braveheart-Chess/braveheart-lichess-bot/issues/10)) ([2d2ee2e](https://github.com/Braveheart-Chess/braveheart-lichess-bot/commit/2d2ee2ef96225391403802b19c428d71e0b6a506))

## 0.1.0 (2026-11-15)


### Features

* migrate the Lichess bot from the engine repository ([#4](https://github.com/Braveheart-Chess/braveheart-lichess-bot/issues/4)) ([d9c5d49](https://github.com/Braveheart-Chess/braveheart-lichess-bot/commit/d9c5d4998f0b3f1e4e533d1665e7fecd2d8160a0))
* own the bot's deployment, pinned to braveheart v0.54.0 ([#8](https://github.com/Braveheart-Chess/braveheart-lichess-bot/issues/8)) ([cf06e6a](https://github.com/Braveheart-Chess/braveheart-lichess-bot/commit/cf06e6a2e8094cef6bc17535a22b83da38d7ee83))


### Bug Fixes

* deploy as the braveheart-bot project so its IAM policy fits ([#9](https://github.com/Braveheart-Chess/braveheart-lichess-bot/issues/9)) ([78116e8](https://github.com/Braveheart-Chess/braveheart-lichess-bot/commit/78116e80a2780f7fcd84514638b4383de0926e72))


### Documentation

* name the organisation's release bot ([#7](https://github.com/Braveheart-Chess/braveheart-lichess-bot/issues/7)) ([9b59072](https://github.com/Braveheart-Chess/braveheart-lichess-bot/commit/9b5907232a46ddb4a89638e38d54297cb426da98))
