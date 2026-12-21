#include "PluginEditor.h"

VstAiDemoAudioProcessorEditor::VstAiDemoAudioProcessorEditor(VstAiDemoAudioProcessor& p)
    : juce::AudioProcessorEditor(&p), processor(p)
{
    // Setup Delay section label
    delayLabel.setText("DELAY", juce::dontSendNotification);
    delayLabel.setJustificationType(juce::Justification::centred);
    delayLabel.setFont(juce::Font(14.0f).bold());
    delayLabel.setColour(juce::Label::textColourId, juce::Colours::white);
    addAndMakeVisible(delayLabel);

    // Delay Time knob
    delayTimeKnob.setSliderStyle(juce::Slider::RotaryVerticalDrag);
    delayTimeKnob.setRange(0.0, 2000.0, 1.0);
    delayTimeKnob.setValue(350.0);
    delayTimeKnob.setColour(juce::Slider::rotarySliderFillColourId, juce::Colour(0xFF4A90E2));
    delayTimeKnob.setColour(juce::Slider::rotarySliderOutlineColourId, juce::Colours::darkgrey);
    delayTimeKnob.setColour(juce::Slider::thumbColourId, juce::Colours::white);
    delayTimeKnob.setTextBoxStyle(juce::Slider::NoTextBox, true, 0, 0);
    addAndMakeVisible(delayTimeKnob);
    delayTimeAttachment = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(
        processor.getAPVTS(), "delayTime", delayTimeKnob);

    delayTimeLabel.setText("TIME", juce::dontSendNotification);
    delayTimeLabel.setJustificationType(juce::Justification::centred);
    delayTimeLabel.setFont(juce::Font(10.0f).bold());
    delayTimeLabel.setColour(juce::Label::textColourId, juce::Colours::white);
    addAndMakeVisible(delayTimeLabel);

    delayTimeValue.setColour(juce::Label::textColourId, juce::Colours::white);
    delayTimeValue.setJustificationType(juce::Justification::centred);
    delayTimeValue.setFont(juce::Font(9.0f));
    delayTimeValue.setText("350 ms", juce::dontSendNotification);
    addAndMakeVisible(delayTimeValue);

    // Delay Feedback knob
    delayFeedbackKnob.setSliderStyle(juce::Slider::RotaryVerticalDrag);
    delayFeedbackKnob.setRange(0.0, 95.0, 1.0);
    delayFeedbackKnob.setValue(35.0);
    delayFeedbackKnob.setColour(juce::Slider::rotarySliderFillColourId, juce::Colour(0xFF4A90E2));
    delayFeedbackKnob.setColour(juce::Slider::rotarySliderOutlineColourId, juce::Colours::darkgrey);
    delayFeedbackKnob.setColour(juce::Slider::thumbColourId, juce::Colours::white);
    delayFeedbackKnob.setTextBoxStyle(juce::Slider::NoTextBox, true, 0, 0);
    addAndMakeVisible(delayFeedbackKnob);
    delayFeedbackAttachment = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(
        processor.getAPVTS(), "delayFeedback", delayFeedbackKnob);

    delayFeedbackLabel.setText("FEEDBACK", juce::dontSendNotification);
    delayFeedbackLabel.setJustificationType(juce::Justification::centred);
    delayFeedbackLabel.setFont(juce::Font(10.0f).bold());
    delayFeedbackLabel.setColour(juce::Label::textColourId, juce::Colours::white);
    addAndMakeVisible(delayFeedbackLabel);

    delayFeedbackValue.setColour(juce::Label::textColourId, juce::Colours::white);
    delayFeedbackValue.setJustificationType(juce::Justification::centred);
    delayFeedbackValue.setFont(juce::Font(9.0f));
    delayFeedbackValue.setText("35%", juce::dontSendNotification);
    addAndMakeVisible(delayFeedbackValue);

    // Delay Mix knob
    delayMixKnob.setSliderStyle(juce::Slider::RotaryVerticalDrag);
    delayMixKnob.setRange(0.0, 100.0, 1.0);
    delayMixKnob.setValue(25.0);
    delayMixKnob.setColour(juce::Slider::rotarySliderFillColourId, juce::Colour(0xFF4A90E2));
    delayMixKnob.setColour(juce::Slider::rotarySliderOutlineColourId, juce::Colours::darkgrey);
    delayMixKnob.setColour(juce::Slider::thumbColourId, juce::Colours::white);
    delayMixKnob.setTextBoxStyle(juce::Slider::NoTextBox, true, 0, 0);
    addAndMakeVisible(delayMixKnob);
    delayMixAttachment = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(
        processor.getAPVTS(), "delayMix", delayMixKnob);

    delayMixLabel.setText("MIX", juce::dontSendNotification);
    delayMixLabel.setJustificationType(juce::Justification::centred);
    delayMixLabel.setFont(juce::Font(10.0f).bold());
    delayMixLabel.setColour(juce::Label::textColourId, juce::Colours::white);
    addAndMakeVisible(delayMixLabel);

    delayMixValue.setColour(juce::Label::textColourId, juce::Colours::white);
    delayMixValue.setJustificationType(juce::Justification::centred);
    delayMixValue.setFont(juce::Font(9.0f));
    delayMixValue.setText("25%", juce::dontSendNotification);
    addAndMakeVisible(delayMixValue);

    // Setup Reverb section label
    reverbLabel.setText("REVERB", juce::dontSendNotification);
    reverbLabel.setJustificationType(juce::Justification::centred);
    reverbLabel.setFont(juce::Font(14.0f).bold());
    reverbLabel.setColour(juce::Label::textColourId, juce::Colours::white);
    addAndMakeVisible(reverbLabel);

    // Reverb Room Size knob
    reverbRoomSizeKnob.setSliderStyle(juce::Slider::RotaryVerticalDrag);
    reverbRoomSizeKnob.setRange(0.0, 100.0, 1.0);
    reverbRoomSizeKnob.setValue(60.0);
    reverbRoomSizeKnob.setColour(juce::Slider::rotarySliderFillColourId, juce::Colour(0xFFF5A623));
    reverbRoomSizeKnob.setColour(juce::Slider::rotarySliderOutlineColourId, juce::Colours::darkgrey);
    reverbRoomSizeKnob.setColour(juce::Slider::thumbColourId, juce::Colours::white);
    reverbRoomSizeKnob.setTextBoxStyle(juce::Slider::NoTextBox, true, 0, 0);
    addAndMakeVisible(reverbRoomSizeKnob);
    reverbRoomSizeAttachment = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(
        processor.getAPVTS(), "reverbRoomSize", reverbRoomSizeKnob);

    reverbRoomSizeLabel.setText("ROOM SIZE", juce::dontSendNotification);
    reverbRoomSizeLabel.setJustificationType(juce::Justification::centred);
    reverbRoomSizeLabel.setFont(juce::Font(10.0f).bold());
    reverbRoomSizeLabel.setColour(juce::Label::textColourId, juce::Colours::white);
    addAndMakeVisible(reverbRoomSizeLabel);

    reverbRoomSizeValue.setColour(juce::Label::textColourId, juce::Colours::white);
    reverbRoomSizeValue.setJustificationType(juce::Justification::centred);
    reverbRoomSizeValue.setFont(juce::Font(9.0f));
    reverbRoomSizeValue.setText("60%", juce::dontSendNotification);
    addAndMakeVisible(reverbRoomSizeValue);

    // Reverb Damping knob
    reverbDampingKnob.setSliderStyle(juce::Slider::RotaryVerticalDrag);
    reverbDampingKnob.setRange(0.0, 100.0, 1.0);
    reverbDampingKnob.setValue(40.0);
    reverbDampingKnob.setColour(juce::Slider::rotarySliderFillColourId, juce::Colour(0xFFF5A623));
    reverbDampingKnob.setColour(juce::Slider::rotarySliderOutlineColourId, juce::Colours::darkgrey);
    reverbDampingKnob.setColour(juce::Slider::thumbColourId, juce::Colours::white);
    reverbDampingKnob.setTextBoxStyle(juce::Slider::NoTextBox, true, 0, 0);
    addAndMakeVisible(reverbDampingKnob);
    reverbDampingAttachment = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(
        processor.getAPVTS(), "reverbDamping", reverbDampingKnob);

    reverbDampingLabel.setText("DAMPING", juce::dontSendNotification);
    reverbDampingLabel.setJustificationType(juce::Justification::centred);
    reverbDampingLabel.setFont(juce::Font(10.0f).bold());
    reverbDampingLabel.setColour(juce::Label::textColourId, juce::Colours::white);
    addAndMakeVisible(reverbDampingLabel);

    reverbDampingValue.setColour(juce::Label::textColourId, juce::Colours::white);
    reverbDampingValue.setJustificationType(juce::Justification::centred);
    reverbDampingValue.setFont(juce::Font(9.0f));
    reverbDampingValue.setText("40%", juce::dontSendNotification);
    addAndMakeVisible(reverbDampingValue);

    // Reverb Mix knob
    reverbMixKnob.setSliderStyle(juce::Slider::RotaryVerticalDrag);
    reverbMixKnob.setRange(0.0, 100.0, 1.0);
    reverbMixKnob.setValue(25.0);
    reverbMixKnob.setColour(juce::Slider::rotarySliderFillColourId, juce::Colour(0xFFF5A623));
    reverbMixKnob.setColour(juce::Slider::rotarySliderOutlineColourId, juce::Colours::darkgrey);
    reverbMixKnob.setColour(juce::Slider::thumbColourId, juce::Colours::white);
    reverbMixKnob.setTextBoxStyle(juce::Slider::NoTextBox, true, 0, 0);
    addAndMakeVisible(reverbMixKnob);
    reverbMixAttachment = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(
        processor.getAPVTS(), "reverbMix", reverbMixKnob);

    reverbMixLabel.setText("MIX", juce::dontSendNotification);
    reverbMixLabel.setJustificationType(juce::Justification::centred);
    reverbMixLabel.setFont(juce::Font(10.0f).bold());
    reverbMixLabel.setColour(juce::Label::textColourId, juce::Colours::white);
    addAndMakeVisible(reverbMixLabel);

    reverbMixValue.setColour(juce::Label::textColourId, juce::Colours::white);
    reverbMixValue.setJustificationType(juce::Justification::centred);
    reverbMixValue.setFont(juce::Font(9.0f));
    reverbMixValue.setText("25%", juce::dontSendNotification);
    addAndMakeVisible(reverbMixValue);

    // Update value displays with lambda callbacks (no arguments)
    delayTimeKnob.onValueChange = [this]() {
        delayTimeValue.setText(juce::String(delayTimeKnob.getValue(), 1) + " ms", juce::dontSendNotification);
    };

    delayFeedbackKnob.onValueChange = [this]() {
        delayFeedbackValue.setText(juce::String(delayFeedbackKnob.getValue(), 1) + "%", juce::dontSendNotification);
    };

    delayMixKnob.onValueChange = [this]() {
        delayMixValue.setText(juce::String(delayMixKnob.getValue(), 1) + "%", juce::dontSendNotification);
    };

    reverbRoomSizeKnob.onValueChange = [this]() {
        reverbRoomSizeValue.setText(juce::String(reverbRoomSizeKnob.getValue(), 1) + "%", juce::dontSendNotification);
    };

    reverbDampingKnob.onValueChange = [this]() {
        reverbDampingValue.setText(juce::String(reverbDampingKnob.getValue(), 1) + "%", juce::dontSendNotification);
    };

    reverbMixKnob.onValueChange = [this]() {
        reverbMixValue.setText(juce::String(reverbMixKnob.getValue(), 1) + "%", juce::dontSendNotification);
    };

    setSize(800, 300);
}

void VstAiDemoAudioProcessorEditor::paint(juce::Graphics& g)
{
    g.fillAll(juce::Colour(0xFF2B2B2B));

    // Draw section borders
    auto leftPanelBounds = getLocalBounds().withRight(getWidth() / 2);
    auto rightPanelBounds = getLocalBounds().withLeft(getWidth() / 2);

    // Delay section border
    g.setColour(juce::Colour(0xFF4A90E2));
    g.drawRect(leftPanelBounds, 2);

    // Reverb section border
    g.setColour(juce::Colour(0xFFF5A623));
    g.drawRect(rightPanelBounds, 2);
}

void VstAiDemoAudioProcessorEditor::resized()
{
    auto area = getLocalBounds();
    int halfWidth = area.getWidth() / 2;
    int padding = 20;
    int knobSize = 70;
    int labelHeight = 20;
    int valueHeight = 20;

    // Delay section
    auto delayArea = area.withRight(halfWidth).reduced(padding);

    delayLabel.setBounds(delayArea.withHeight(30));

    auto delayKnobsArea = delayArea.withTop(50);
    int knobSpacing = delayKnobsArea.getWidth() / 3;

    // Delay Time
    int x1 = delayArea.getX() + knobSpacing / 2 - knobSize / 2;
    delayTimeKnob.setBounds(x1, delayKnobsArea.getY(), knobSize, knobSize);
    delayTimeLabel.setBounds(x1 - 20, delayKnobsArea.getY() - 25, knobSize + 40, labelHeight);
    delayTimeValue.setBounds(x1 - 20, delayKnobsArea.getY() + knobSize + 5, knobSize + 40, valueHeight);

    // Delay Feedback
    int x2 = delayArea.getX() + knobSpacing + knobSpacing / 2 - knobSize / 2;
    delayFeedbackKnob.setBounds(x2, delayKnobsArea.getY(), knobSize, knobSize);
    delayFeedbackLabel.setBounds(x2 - 20, delayKnobsArea.getY() - 25, knobSize + 40, labelHeight);
    delayFeedbackValue.setBounds(x2 - 20, delayKnobsArea.getY() + knobSize + 5, knobSize + 40, valueHeight);

    // Delay Mix
    int x3 = delayArea.getX() + knobSpacing * 2 + knobSpacing / 2 - knobSize / 2;
    delayMixKnob.setBounds(x3, delayKnobsArea.getY(), knobSize, knobSize);
    delayMixLabel.setBounds(x3 - 20, delayKnobsArea.getY() - 25, knobSize + 40, labelHeight);
    delayMixValue.setBounds(x3 - 20, delayKnobsArea.getY() + knobSize + 5, knobSize + 40, valueHeight);

    // Reverb section
    auto reverbArea = area.withLeft(halfWidth).reduced(padding);

    reverbLabel.setBounds(reverbArea.withHeight(30));

    auto reverbKnobsArea = reverbArea.withTop(50);
    knobSpacing = reverbKnobsArea.getWidth() / 3;

    // Reverb Room Size
    int rx1 = reverbArea.getX() + knobSpacing / 2 - knobSize / 2;
    reverbRoomSizeKnob.setBounds(rx1, reverbKnobsArea.getY(), knobSize, knobSize);
    reverbRoomSizeLabel.setBounds(rx1 - 20, reverbKnobsArea.getY() - 25, knobSize + 40, labelHeight);
    reverbRoomSizeValue.setBounds(rx1 - 20, reverbKnobsArea.getY() + knobSize + 5, knobSize + 40, valueHeight);

    // Reverb Damping
    int rx2 = reverbArea.getX() + knobSpacing + knobSpacing / 2 - knobSize / 2;
    reverbDampingKnob.setBounds(rx2, reverbKnobsArea.getY(), knobSize, knobSize);
    reverbDampingLabel.setBounds(rx2 - 20, reverbKnobsArea.getY() - 25, knobSize + 40, labelHeight);
    reverbDampingValue.setBounds(rx2 - 20, reverbKnobsArea.getY() + knobSize + 5, knobSize + 40, valueHeight);

    // Reverb Mix
    int rx3 = reverbArea.getX() + knobSpacing * 2 + knobSpacing / 2 - knobSize / 2;
    reverbMixKnob.setBounds(rx3, reverbKnobsArea.getY(), knobSize, knobSize);
    reverbMixLabel.setBounds(rx3 - 20, reverbKnobsArea.getY() - 25, knobSize + 40, labelHeight);
    reverbMixValue.setBounds(rx3 - 20, reverbKnobsArea.getY() + knobSize + 5, knobSize + 40, valueHeight);
}
