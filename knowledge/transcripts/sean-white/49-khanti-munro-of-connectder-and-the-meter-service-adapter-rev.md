# Khanti Munro of ConnectDER and the meter service adapter revolution
Sean White's Solar and Energy Storage Podcast — 34 min

**Speaker A [00:00]:** Hello and welcome to Shaun White's Solar and Energy Storage Podcast. Today, our very special guest is Conti Monroe, and I am gonna introduce him by looking up some things on his LinkedIn page, some of his credentials and things like that. But I think the most important credential that Conti has is he's endorsed by Johnny Weiss, who's a saint in the solar industry. How did you get that from a saint, Conti?

**Speaker B [00:27]:** Oh, interning with Johnny many, many years ago, camping out and taking every class that he offered and helping with their lab yard and everything. Yeah, he's a true mentor of mine for sure.

**Speaker A [00:38]:** Yeah, super nice guy and we all miss him a lot. He's in heaven right now. He's in solar heaven. He's having a blast.

**Speaker B [00:44]:** Yeah, sure of it.

**Speaker A [00:46]:** And so you're doing some other things too, besides getting endorsed by saints and things like that. And so you are the senior product manager of Connector. Do I pronounce that right? Connector? Is that the right way to say it?

**Speaker B [00:59]:** Yeah, it's a play on the word, right? A lot of people say connect-er, but yeah, company's Connector.

**Speaker A [01:05]:** And so I know them for making this thing, which you can call maybe a meter base adapter or something like that. I'll let you tell people more about it. I know you do other things. I remember a couple of times you were in my class at Alt+E with the Alt+E conference, and one time you brought one of these in and you were like, this is great. And we're trying to figure out this one code thing about this. I remember you were asking me in class and I was like, you know more about this than I do. I think I said, you're very smart. I know you are. So tell us about what you're up to.

**Speaker B [01:37]:** Connector pioneered the meter socket adapter. They're often referred to as meter collars in the space.

**Speaker A [01:44]:** Meter socket adapter.

**Speaker B [01:45]:** Yeah. MSA is what's more standardized.

**Speaker A [01:49]:** Does that make you a— instead of a blue collar worker, you're a meter collar worker?

**Speaker B [01:53]:** I am now. Yeah, you can say that. Collar is kind of like something around your neck. Meter socket adapters goes in between something. I don't know, but the codes and standards are coalescing around an MSA, so that's what we use. But yeah, meter socket adapters, meter collars, they're not new. Utilities have used them for a long time for whole house surge protection or meter form conversion, stuff like that. But Connector pioneered them for DERs. So solar primarily, and now EVs and batteries.

**Speaker A [02:23]:** So maybe like you can tell us about all these different initials that you have there. So DER, MSA, all that. Most people, I don't think, know what that means.

**Speaker B [02:32]:** Oh, come on, Sean. This is your podcast. Everybody knows what that means, right? DER is distributed energy resource. So not power plant, right? Micro. power, solar PV, dispatchable mobile power, EV battery storage, all those things. So Connector's mission is really to create products that support DERs such as those things. MSA is just short for meter socket adapter or meter collar.

**Speaker A [02:59]:** Yeah.

**Speaker B [03:00]:** So the founder started like 14 years ago and was basically like, hey, interconnecting solar to a home is a pain in the rear. You gotta get into the house or into the service panel and they've gotta find breaker space and you know, who touched it last? It's messy in there. There's busbar calculations and rules and all these things. Why not just plug in at the meter somewhere and we're done? And so—

**Speaker A [03:25]:** Yeah.

**Speaker B [03:26]:** That's what Connector's been up to. And most of my experience with Connector products has been, is just much more elegant, streamlined supply-side connections for PV systems, right? Hundreds and hundreds of systems we just standardized around instead of a supply-side tap as we Incorrectly call it.

**Speaker A [03:43]:** Yeah, so supply side, what you're talking about is connecting between the meter and the main breaker. So the meter is still on the utility side, and then there's a connection that you could put solar batteries or EV or something like that between where the meter is saying how much electricity you used, like your main service panel.

**Speaker B [04:03]:** Exactly. Yeah, avoiding all the headaches of connecting, you know, on the load side. And even some of the headaches of connecting on the line side via standard methodologies, right? Tap boxes or piercing connectors, things that, you know, have their own downsides. Now you're just plugging in—

**Speaker A [04:19]:** That are messy and can smolder and spark if you don't tighten them right.

**Speaker B [04:24]:** Exactly. So, you know, that avoids that, right? You take out the utility meter, plug in the meter socket adapter, the meter goes back into the meter socket adapter, and now you have this kind of Plugable interface on the outside of the house to connect these DERs to.

**Speaker A [04:40]:** And it's been some time since I first saw one, probably like 10 or 15 years ago. I don't remember which company that was that made it, but I think when they first came out, utilities were very nervous because it's close to the meter. So is that part of your—

**Speaker B [04:56]:** Well, the reason there's not a ton of competition is, can you imagine if you were engineering new refrigerators or microwaves and I said, yeah, it's great, but you have to have every single utility in the country approve your microwave design. It's not for the faint-hearted, you might say. So Connector's built out a whole market opening team. That's all they do is just work with utilities, educate them on how, you know, meter socket adapters doesn't equal free energy. It's still on the load side of the meter. Like, it's okay, you still get the bill, but there's a learning curve there and you're playing in their sandbox. So yeah, it's definitely part of the equation. You have to have utility.

**Speaker A [05:32]:** Like they have those little tags on the meters and they don't like people taking those things off or touching the meter. You hear people that hook up a solar system and just turn it on to see if it works and it sends a little bit of electricity the other direction. And then like 5 minutes later, somebody pulls up because they're watching you. Big Brother's watching you through that smart meter. Of course, we all know.

**Speaker B [05:55]:** Yeah.

**Speaker A [05:56]:** And they can tell what's happening.

**Speaker B [05:57]:** And yeah, I mean, you're out west, you know, in California. MSAs can only be installed by the utility, you know, meter technician, hard stop, right? Bar none. Then you have other places, you know, Arizona, it's kind of a joint meetup where the installer might still be able to install it, but the utility has to be there, right? So there's some coordination. And then you have kind of the wild, wild west, which is always my favorite. And that's some places like, you know, here in Vermont where I live, but also parts of Colorado, New Jersey, other areas where the installer actually can pull a meter. Install a meter socket adapter, put the meter back, and safely put it all back together, which is much faster and easier, as you might imagine.

**Speaker A [06:37]:** There's so many different rules. Do you have anything like a map or, you know, of where the rules are different for different places? It might even be like different amongst different utility areas, authorities having jurisdictions, you know, cities, just inspector to inspector of like where you can use that or who you have to talk into using that. And you probably do a lot of explaining, I guess, to inspectors and people making policies.

**Speaker B [07:05]:** So I'm on the product team. You know, my past is managing projects and people, and now I'm managing the thing, right? The hardware, which is pretty interesting. But we have team members that do exactly that, right? It's just training, working with utilities. Yeah, there's a section on the website that's, I think it's called Check Availability, where you can see state by state which utilities have approved it. And then we have team members that will just work with the installer to say, oh, you're working with X utility. Okay, they're a little more difficult, you know, try this. But yeah, it's part of the equation for sure.

**Speaker A [07:39]:** And so then I assume you can have a map and you can like get a pen and you can color in the place that lets you use it. And then your goal in life will be to have the whole map colored in. Is that the way it's going? It's not going backwards, is it, anywhere?

**Speaker B [07:55]:** No. Well, some utilities try and go backwards. There's a lot of utilities that are trying to go forwards and some that are kind of stuck in their ways for the last 100 years, right? Until some of their team retires, which happens every year. But yeah, the momentum is building. For example, most folks are familiar in California with Rule 21, right? There's a new Rule 31.

**Speaker A [08:16]:** You can tell us about it though.

**Speaker B [08:17]:** Well, just about, you know, interconnection and interconnection rules and islanding and those type of things, right? In terms of interactive systems with the grid. just high level. But Rule 31 is hot off the presses and that has to do with customer-owned meter socket adapters. So these are real now, right in the eyes of the PUC and other entities in California. So the momentum is definitely building, you know, as more and more— so PG&E and the big IOUs in California just approved our islanding adapter, which is our latest meter socket adapter. So yeah, that is the end goal, is to get them Universally approved. But as you've alluded to, it's not like a one shoe fits all, right? Each utility has a different take on it.

**Speaker A [08:57]:** So maybe you could tell us about these different types of meter socket adapters. And I know I was talking to Bill Brooks too about— and he was recommending using one that wasn't going to go under the utility meter. Like you would just put your own meter there somewhere. And so you could have some of the benefits of using that. And so I remember talking to you a while back, some years ago, You had one that was for charging EVs. So if you have somebody with a house with 100-amp service and they want to stick on like a 40 or 50-amp EV breaker, the service couldn't handle it. So it would be sort of like a supply-side connection, but then it could communicate with the EV and slow down the charging with the EV charger communications.

**Speaker B [09:41]:** Yeah.

**Speaker A [09:42]:** Do you have a name for that one?

**Speaker B [09:43]:** So 3 main products: solar, Meter socket adapter, Solar MSA, EV MSA, and now our Islander. You picking up the trend here?

**Speaker A [09:53]:** All right.

**Speaker B [09:54]:** MSA.

**Speaker A [09:55]:** So they have a sailboat called an Islander. You should get an Islander 36 like Chad Medcroft used to have.

**Speaker B [10:01]:** Okay, there you go. I thought for sure we weren't going to get the trademark on the term Islander because there's a lot of them from people to seafood restaurants and boats, but we got it, which is interesting. Yeah, so Solar MSA is the supply side. Solar connection. EVMSA, as you alluded to, is a load. It supports a load, but because it's on the supply side of the service disconnect, still on the load side of the meter, the main breaker can't protect that load, right? It's net add of load. And so inside the EVMSA is some basic load management functionality whereby it monitors the whole house consumption and says, okay, if the house plus this branch circuit feeding the EV or the heat pump, for example, or a hot water heater, a controllable load exceeds the continuous current rating of the service or the instant rating of the service, it'll just open a relay and basically shut off the EVSE, the EV charger temporarily, wait for, you know, you to stop cooking or get out of the hot tub and close the lid and the load to come down. And then—

**Speaker A [11:04]:** Yeah.

**Speaker B [11:05]:** Relay closes and the EV starts charging again. Yeah.

**Speaker A [11:09]:** Hot tubs are very important. I call those critical loads.

**Speaker B [11:12]:** Critical. Exactly. Yeah. Yeah. That's medically necessary to many of us. Yes. Sit in a tub of hot water. I know. And then lastly, the Islander is what we're just bringing to market now. We're just in pilot phase in PG&E land right now. And that is for storage, both stationary storage in the basement, in the garage, or mobile storage, vehicle-to-home type of stuff. So that provides whole house isolation with an MID or a microgrid interconnect to Maybe tell us how that works. So Connector makes meter socket adapters, not inverters and all kinds of other fancy electronics. There's plenty of people doing that and batteries. But as you know, in parts of the country like California where you have a meter main combination panel, right, where your meter socket and your breaker box, same box, basically same box. Yeah. Outside, it's very, very difficult to cut in a transfer switch or an MID. Right? Microgrid interconnect device, never mind CTs or current sensors or islanding microgrid type of operations. So you end up doing all these fancy expensive things like moving all of your circuits into a subpanel or replacing the whole service equipment altogether. It's very expensive. So what Islander does is same idea, same form factor, right? It's this wonderful grapefruit form factor as they call it. And you put it behind the meter. And it has that whole house transfer switch in it. And then a communications cable that goes to third-party energy storage systems that have partnered with us or integrated with us. For example, Franklin, Whole House, Lunar, SolarEdge, you know, a number of others. And it's a bidirectional communications, right? So we're sending the voltage and the current data to these systems. And they're waiting for the grid to go down or to have a fluctuation that's out of spec with their UL 1741 power control system decisioning. And then they send the command back to say, okay, you know, grid's down, we gotta back up the house. And the islander opens the MID, the switch, and isolates the house. And now the battery and the backup system provide backup to the house. And it all happens, you know, Blinklessly or very quick.

**Speaker A [13:30]:** Pretty cool.

**Speaker B [13:31]:** It's super neat, right? I mean, it's not, it's not like you can't do that other ways with like a Gateway type of box. But again, if you have those meter main combos, you can't really cut it in. You have to do quite a bit of circuit relocation work to make that happen.

**Speaker A [13:46]:** Yeah. So like a lot of these companies, like you said Gateway, I guess that's the Tesla one.

**Speaker B [13:50]:** They all have them.

**Speaker A [13:51]:** And it's like their name for a microgrid interconnect device and Yeah, they all have them. And so what they do is they disconnect from the utility and then they signal the inverter to go into backup mode. And so they all have their own special one. And now you come up with one so people don't need those special ones. Are people out to get you? Are there like people parked out in front of your house in black cars, like the Gateway people, the Gateway Mafia?

**Speaker B [14:17]:** Well, yeah, you know, you know, ironically, everybody that has a Gateway is wanting to talk to us because the Gateway is an expensive box that needs a lot of help to be able to integrate it. So the same companies that all have gateways, you know, except for say Tesla who has their own similar device, they all want to talk because they're looking for a more cost-effective way, especially now, you know, with the ITC going away and everybody looking to figure out how to save on their install.

**Speaker A [14:44]:** I guess there's like just different ways to set these things and they'll work with CTs like Current measuring devices. Current transformers is what you call 'em. It works over, you put it over a wire and it tells which way the power's going and how much alternating current. And so it would be also a type of an energy management system or part of an energy management system, I guess you could say.

**Speaker B [15:06]:** The Islander, the MSA is not in itself an EMS. You can hear my dog sparking here.

**Speaker A [15:11]:** That's good.

**Speaker B [15:12]:** Or a PCS.

**Speaker A [15:13]:** We like dogs.

**Speaker B [15:14]:** Yeah.

**Speaker A [15:15]:** You can hear my cats barking too.

**Speaker B [15:18]:** But it becomes a critical component of the third-party energy storage systems, PCS. You're basically moving the MID, the switch, from the gateway to the MSA. In itself, it's a standalone device. It's governed by a different UL standard, which is UL 414, which has to do with meter sockets, meters and meter sockets.

**Speaker A [15:38]:** Mm-hmm.

**Speaker B [15:39]:** But once one of these ESS, you know, energy storage systems uses Islander, integrates with Islander, they relist their our control system to include Islander as a critical component.

**Speaker A [15:50]:** So they have to have software that's compatible with your software. And perhaps, are you sort of setting a standard for this type of thing? Like, is it an open-source type of software or can anybody use it?

**Speaker B [16:05]:** Yeah, so right now we have 2 formats. One is an analog format, which is just sending the raw data. Yeah. Raw voltage, current, whole house voltage.

**Speaker A [16:15]:** Analog, is that sort of like cassette or DVD?

**Speaker B [16:19]:** Yeah, it's more of like, uh, yeah, cassette, I guess.

**Speaker A [16:23]:** Or vinyl.

**Speaker B [16:23]:** It's basically saying, hey, everybody wants a different communication layer, right? And most of them are a digital protocol. That's your CAN bus, your Modbus, and all those things. So the initial version, the analog version just says, hey, you guys figure that out. Here's your raw data. And you convert it to whatever digital protocol you want on your side. But where we're headed is a digital version where we output, you know, where you can just plug an Ethernet wire, you know, directly into the product and get all the data that you need to make that PCS decision.

**Speaker A [16:59]:** We interrupt you for a very important announcement. Shaun White's Solar and Energy Storage Podcast has been brought to you by Shaun White's Solar and Energy Storage Podcast. That's right, Shaun White is sponsoring his own podcast. And he wants to remind you to go check out some of his classes. You can go to solarsean.com, that's solar, S-E-A-N, .com, and then click on the links to check out his classes. You can check out his heat spring classes, and you can also hire him to teach classes for you, like at your company, something like that. Now back to the show. And what makes an energy management system? So it would be like a system, so it'd be like different components. And it might be your device, like an islander, and also some inverter company that you're working with.

**Speaker B [17:51]:** Yeah.

**Speaker A [17:52]:** And other things too. How does that work with energy management system listing or power control system, energy management system, kind of interchangeable, or correct me?

**Speaker B [18:01]:** Well—

**Speaker A [18:01]:** If you have a better answer.

**Speaker B [18:02]:** Well, yeah, I mean, you may know more than I do on this front. It's changing and we've gone from EMS to PCS to EMS. I think we're back in the— PCS range, although I have—

**Speaker A [18:11]:** Yeah, 2026 NEC is back to PCS.

**Speaker B [18:14]:** Yeah, back to PCS. Right. And now we have a new UL standard, UL 3141, which is pulling that PCS part out of UL 1741. Yeah, I'm getting out of my lane a little bit, candidly, Sean, because this is where we're really leaning on our inverter and energy storage partners who already have to get these listings for their systems. to just say, hey, keep doing what you're doing. Just take our device as a critical component, right? As the MID and just wrap it into your listing, right? So when they go to list their system and show that they have the metering, the inverter, you know, all the brainpower to do that type of fancy decisioning, they just have to show that the MID moved from one box to another. It's not that hard.

**Speaker A [18:59]:** So maybe you can list off The different inverters that your Islander works with?

**Speaker B [19:06]:** Yeah. So at RE+ last month, we had 4 of them in our booth, and that was SolarEdge, FranklinWH, Lunar Energy, which they're newer, but they're out in the Northern California, great group too. And then EcoFlow was the other one that they just come out with the Ocean system, which is pretty interesting. Those are kind of the top 4 that are coming to market first with us, but we have about 20 plus more that are in different stages of integrating with Islander. That's pretty exciting.

**Speaker A [19:38]:** All right.

**Speaker B [19:38]:** A lot of interesting partnerships developing.

**Speaker A [19:40]:** So you're keeping pretty busy. And did you invent a lot of this stuff? Like, do you have patents?

**Speaker B [19:46]:** Well, Connector as a company has probably a dozen patents and, you know, a handful more pending. I think my name is on One and pending on another one, which is pretty neat. I've never— Wow. Wow.

**Speaker A [19:59]:** Your name's on a patent. Oh, I'm not worthy.

**Speaker B [20:01]:** Yeah.

**Speaker A [20:02]:** Did you ever see Wayne's World when they go see Alice Cooper and they're like, got backstage passes and Alice Cooper comes up to Wayne and Garth and they get on their knees and they're like, we're not worthy.

**Speaker B [20:11]:** Okay. Yeah. Well, no.

**Speaker A [20:13]:** So you're a patent holder.

**Speaker B [20:14]:** Yeah. Wow. I'm one of many on the patent. That was for the EV one. And then the islanding one is coming up. So yeah, no, it's neat stuff. It's definitely a niche space that I think will help a lot in kind of the 2026 market of like, how do we make installing cheaper and faster and quicker and more standardized? Because, you know, it wants the tax credit.

**Speaker A [20:35]:** What would happen if I took your different adapters? So what, you have the EV one, you have the Islander, and what do you call the other one?

**Speaker B [20:44]:** Solar, Solar MSA.

**Speaker A [20:45]:** The solar one for a supply-side connection. What if I put all 3 of those on top of each other? What would happen? What if I put 17?

**Speaker B [20:54]:** The homeowner would fire you because it would look like a terribly weird phallic thing sticking out on the side of your house.

**Speaker A [21:01]:** I'm into that kind of stuff.

**Speaker B [21:02]:** I don't know. Yeah, well, we specifically say in the manual you're not allowed to do that.

**Speaker A [21:07]:** Oh man, but who follows instructions? Come on.

**Speaker B [21:10]:** I know, I know. Give Greg Smith a call and ask him for his RTFM t-shirt. I need a new one, I think.

**Speaker A [21:17]:** I know, and he probably just tells us to follow instructions, and then I bet you, you go to his house, it's like he doesn't follow instructions.

**Speaker B [21:24]:** Do you think he barbecues the way of the manual for his—

**Speaker A [21:28]:** Oh, I'm sure. Yeah, yeah, he's got his Weber manual out.

**Speaker B [21:33]:** What's that? I said, I see you, Greg. He's going to come after me for that one.

**Speaker A [21:37]:** Yeah, and so if people don't know, we have links to the podcast. Greg's been on the show a number of times, and we'll put that in the notes. And he's famous for RTFM— read the something manual— because he works for different solar inverter and battery and optimizer type companies that people call him every day, and he just tells them to read the manual because they ask him questions and it's all in the manual. And we know that one of the problems with Um, testosterone is it makes people not read manuals.

**Speaker B [22:10]:** I hadn't heard it put that way, but yes, that is true. I also think it's small point font and long booklets of information. We have to figure out how to— a way that I think was talking to Greg about this recently. How do we make them into, you know, 2-minute informational clips?

**Speaker A [22:27]:** You know, what's kind of cool actually is you can now like upload it to your AI. And then you can ask it questions.

**Speaker B [22:35]:** Well, that's true.

**Speaker A [22:36]:** And then you could like be driving down the road and just be like, what happens if I put it in upside down with 3 different islanders on top of each other? And it'll tell me that it's against the rules.

**Speaker B [22:48]:** Violation of 110.3.

**Speaker A [22:51]:** But if you did put 17 in a row, then you would have to start making these things that balance it on the end. Like you have instructions, like you take a 2x4 And stick it on the 17th one to support it.

**Speaker B [23:04]:** So 2 things I have to say to that. So first is, this is a thing in the standard, in UL 414 Supplement C. Basically, they're worried about a kid or snow falling off your roof, knocking a meter socket adapter and a meter out of the socket, right? Because you're making it protrude out now. So there's a new requirement that you have to be able to sustain, I think it's 75 pounds. of weight pulling down on the meter socket adapter, because that was an argument from the utilities that says, oh no, no, somebody's going to hang on this, or snow will fall off your roof and it's just going to pop off, right? So we have to meet more rigorous testing on that front. But the other thing I wanted to say, Sean, was that the next version of Islander is actually trying to address that very, you know, why would you put 17 leaves in a row?

**Speaker A [23:51]:** I hate it when people start quoting UL 414 Supplement C on me, you know.

**Speaker B [23:56]:** It's like I got to quote something on you. You know the NEC more than I do. But the reason is because you want to put multiple DERs behind one meter socket adapter, meter collar. So the second version—

**Speaker A [24:08]:** You'd be making more money if you could sell 17.

**Speaker B [24:11]:** Yeah, that's true. But the second version will have a power connection, so it'll bring back the AC power connection up to about 100 amps to the adapter. So now you have the switch the telemetry or the data connection, and now you have 100 amps of supply-side interconnection point. So now you can have a subpanel that has your solar, your EV, your storage, everything kind of built in, all connected to one point on a meter socket adapter. So you don't need to go in the house for interconnecting power, and you don't need to go in the house for communications. It's all just right there. So that's what I'm working on now, which is pretty cool.

**Speaker A [24:48]:** Have you ever put 2 in series yourself just while you're doing experimenting?

**Speaker B [24:55]:** Only in the lab, yeah. Yep.

**Speaker A [24:58]:** And what happened? It's like big fire or something like that?

**Speaker B [25:01]:** No, but higher potential of problems.

**Speaker A [25:04]:** It didn't fall on your head?

**Speaker B [25:06]:** No, not immediately, but it wouldn't take much.

**Speaker A [25:09]:** So is your lab near where you are in Vermont?

**Speaker B [25:13]:** No, it's in Philadelphia. So, okay.

**Speaker A [25:16]:** Do you go there often?

**Speaker B [25:17]:** At least quarterly, maybe a little more for team meetings and stuff.

**Speaker A [25:22]:** Grab a cheesesteak.

**Speaker B [25:24]:** Yeah. Yeah, it's an interesting city, that's for sure. Uh-huh. Yeah. But yeah, no, it's a good company doing good things. It's a nice change from managing residential installations, which I was doing for quite some time.

**Speaker A [25:35]:** So no, it sounds like a lot of fun, like doing what you're doing. I remember when I first saw these things and then maybe a little bit later, there was this video from San Diego Gas and Electric, and I'm not sure if it was your brand or not. It might have been. And it was like only the utility could install it. And they're like, this will save you lots of time and money, where otherwise if you're going to install solar, you need to do a panel change. And then they're like, they get a sledgehammer and they start tearing down the— all this stucco and framing so they could put in a bigger You know, and they're like, this'll cost you $20,000 if you don't use our special San Diego Gas and Electric method of doing things, which was essentially just doing a supply-side connection. And so I guess the one that's your solar one doesn't really need electronics in it?

**Speaker B [26:27]:** No, it's a super simple, dumb device. It just facilitates an interconnection with a 2-pole circuit breaker built in.

**Speaker A [26:35]:** And it's just like a supply-side connection. But that's pretty cool that you fit the electronics in there. Do you run out of space? And like when you're switching things off, what kind of switch is it? Is it like, I mean, it's gotta be able to break 200 amps, I guess, right?

**Speaker B [26:51]:** Well, so it depends on which product you're talking about, right? The solar product, it only has overcurrent protection on the solar circuit. Yeah. Right. So not that one. Yeah. The Islander currently doesn't have a power connection. But the whole house MID does break the full 200 amps current going from the utility to the house. So it has to be rated for 200 amps.

**Speaker A [27:15]:** So inside the meter adapt, the islander, there's a 200 amp disconnect in there. And is it hard to fit it in there? Is it sort of like a normal 200 amp breaker?

**Speaker B [27:26]:** It's a slightly different form factor, but yeah, I like to joke with some of our team. It's kind of like fitting an orange inside of a grapefruit. It's a very limited form factor. It's also, as you might imagine, it's really hard to pass 200 amps through something the size of a grapefruit and not get too hot, not overheat, which is a problem for utilities. It's a problem for the standards. The connector engineers are incredible. I mean, we figured out how to do it without fans and just dissipate that heat. It's pretty neat.

**Speaker A [27:53]:** And how does it reset?

**Speaker B [27:55]:** It can only reset by the partner equipment. So the partner equipment is taking the data that we're collecting and sending it to it and saying, is the grid up? Is the grid down? Is the grid good? Is the grid bad? Is everything safe? And it does all that per its PCS listing. And it'll say, oh, okay, grid is back. Let's check the quality of the grid, do our sync, and then send the command back to us to reclose the MID and restore power.

**Speaker A [28:21]:** So like to reclose a circuit breaker, you have to use some, a form of renewable energy called muscle. And you take your fingers and you flip the switch and, you know, you're like setting a spring in there. How does that happen? Do you have like little servos in there or is it some kind of electronic device?

**Speaker B [28:40]:** Well, it's a, you know, relay operates a little differently than a mechanical circuit breaker. And I'm not an engineer, so I don't want to butcher the answer to that. But in short, we have a power supply to have that oomph in there to do the actuation part. But we're relying on the partner to send the command, basically the green light, red light, you know, can we discharge a capacitor and, you know, open that relay or close that relay really quickly? And we're just constantly waiting for that command to do it. But the relays are different than circuit breaker in terms of how they actually actuate.

**Speaker A [29:11]:** And so it's reading the grid too. So it's looking at UL 1741, that's what inverters use and other electronic equipment. And there's different types of UL 1741, but just to kind of generalize, If something is not working at 60 cycles per second, if it's off by less than a cycle per second, or if it is 10% above or 12% below nominal voltage. So like, you know, 264 to what is it, 211, something like that, then it has to turn off. And there's different things too that we have like voltage and frequency ride-through and stuff like that for like UL 1741 SA or SB and all those types of things. But is that in the software inside of this meter-based Grapefruit?

**Speaker B [30:06]:** So I can quote 414. I can't quote 414, but you can quote 1741?

**Speaker A [30:10]:** Well, I kind of said what it was, you know.

**Speaker B [30:16]:** I'm just kidding. No, it's not in the Grapefruit. It's in the partner system, right? So we figured, okay, you're already doing all that stuff. You keep doing that stuff. We'll just send you the inputs, the data that you need to be able to decide whether it's grid following or grid forming. And that way we kind of stay in our lanes and we keep building meter socket adapters and they keep building energy storage systems, inverters, and then they work together in harmony in that way. Otherwise you end up with kind of multiple redundant layers of decisioning and software and it gets a little messy. So we haven't gone that path.

**Speaker A [30:49]:** Yeah. Did you know that grapefruits are energy storage? They have calories which can be converted to kilowatt hours and—

**Speaker B [30:57]:** I learn something new every day. I love grapefruits. I mean, that's why I use it as an analogy all the time where I just think it's the fruit closest to the size of our device. But cool.

**Speaker A [31:08]:** I'd like to check out your factory someday or something and Check out some of these grapefruits and see how you fit those oranges in there and all that kind of stuff. It's pretty cool what you're doing.

**Speaker B [31:19]:** Yeah, there'll be a fruity party, I'm sure. Yeah, come on down to Philly, or next time you want to see some beautiful foliage in Vermont, come up this way. I'm actually going to be installing an Islander on my house this week along with the new Franklin battery, which I'm pretty excited about.

**Speaker A [31:35]:** All right, awesome.

**Speaker B [31:36]:** Yeah, welcome anytime.

**Speaker A [31:38]:** You're in Vermont. Do you know Bernie Sanders?

**Speaker B [31:40]:** Yeah, I believe it or not, I was actually part of the team that put solar on one of his houses up in Burlington.

**Speaker A [31:46]:** Oh yeah.

**Speaker B [31:47]:** I know him barely. Well, I can't say I know him well, but I know who he is very well.

**Speaker A [31:51]:** Did he yell at you while you were doing it? Like, hey.

**Speaker B [31:53]:** So he didn't yell, but when the system was commissioned and the team was kind of excited to see his glorious reaction, he didn't look happy at all. And his comment, and I'm not going to try and impersonate him because I'll fail, was along the lines of like, what's there to be happy about if I'm the only one on the whole neighborhood block that can do it? Who cares? It was true Bernie fashion, was kind of like, until everyone's got solar on my block, I'm not happy, you know? And it was a very modest, like, 5 kW, 6 kW system.

**Speaker A [32:25]:** Was there like news crews there or anything like that?

**Speaker B [32:28]:** No, it was very, very chill and had to be American-made. equipment. He was very particular about some of that stuff. But yeah, Bernie's a good guy.

**Speaker A [32:37]:** So he's got some connector devices happening at his place.

**Speaker B [32:43]:** I have to go back and look if he got a connector, if he didn't need one or not. It was a number of years ago. I wasn't a connector at the time.

**Speaker A [32:50]:** Okay. And anything else you want to talk about, or secrets, or, you know, gossip or anything like that?

**Speaker B [32:56]:** You have Bill Brooks's other cell phone number? I, I You must know. Just kidding. Yeah, yeah, yeah. It's good to connect. It was nice to see you in Vegas. That's an interesting city. I hear they're doing the show there for a few more years at least.

**Speaker A [33:10]:** Yeah, it sounds like it. Yeah, I think they just can't fit in any other place. They're too big unless they want to go to China or Germany or something. Wouldn't that be fun if, you know, RE+ went to some other country?

**Speaker B [33:23]:** That would be really cool. Although if I'm with Connector, I probably wouldn't go because most meters in Europe. Yeah. They're not ANSI type meters. So yeah, we got to use grapefruits. They use some other type of food, kumquats or whatever. Yeah. Yeah. I don't know. Kind of fruit meters or something. It's weird. But no, thanks for having me on, Sean. I've been looking forward to it.

**Speaker A [33:45]:** Well, thanks so much, Conti Munro, Senior Product Manager at Connector. And how do people find you and Connector?

**Speaker B [33:53]:** kmunro@connector.com. K-M-U-N-R-O. LinkedIn is always a good one as well.

**Speaker A [33:59]:** All right, cool. We'll put some of those things in the show notes. And thanks for listening to Shaun White's Solar and Energy Storage Podcast, where you can get yourself educated. You can get yourself a NABCEP PV Installation Professional certification just like Conti Monroe. And how long ago did you first get your first PVIP, Conti?

**Speaker B [34:23]:** I think I've recertified at least 3 or 4 times, so since that Before or after 1980? After 1980.

**Speaker A [34:33]:** After 1980. So that's pretty awesome. I'm also after 1980, and especially since we're just messing around and NAPCEP hasn't been around that long, but everybody should get NAPCEP certified just like we are.

**Speaker B [34:48]:** Woo!

